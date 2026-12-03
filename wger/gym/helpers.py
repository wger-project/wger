# -*- coding: utf-8 -*-

# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License

# Django
from django.contrib.auth.models import (
    Permission,
    User,
)
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.utils import timezone


def get_user_last_activity(user):
    """
    Find out when the user was last active. "Active" means in this context logging
    a weight, or saving a workout session.

    :param user: user object
    :return: a date or None if nothing was found
    """
    # wger
    from wger.manager.models import (
        WorkoutLog,
        WorkoutSession,
    )

    dates = []

    # The day is derived in the member's zone, not in the one of the trainer
    # looking at the list
    tz = user.userprofile.zone_info

    # Check workout logs. They use datetimes, the sessions and the user cache
    # only dates
    last_log = WorkoutLog.objects.filter(user=user).order_by('date').last()
    if last_log:
        dates.append(timezone.localdate(last_log.date, timezone=tz))

    # Check workout sessions
    last_session = WorkoutSession.objects.filter(user=user).order_by('datetime_start').last()
    if last_session:
        dates.append(timezone.localdate(last_session.datetime_start, timezone=tz))

    return max(dates) if dates else None


_CSV_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def sanitize_csv_cell(value):
    """
    Neutralise spreadsheet formula triggers in a CSV/TSV cell.
    """
    s = '' if value is None else str(value)
    if s and s[0] in _CSV_FORMULA_PREFIXES:
        return "'" + s
    return s


def is_same_gym(user_a, user_b):
    """
    Check whether two users belong to the same gym.

    Returns ``True`` only when both users are members of the same, non-null gym
    """
    gym_a = user_a.userprofile.gym_id
    gym_b = user_b.userprofile.gym_id
    return gym_a is not None and gym_a == gym_b


def is_any_gym_admin(user):
    """
    Small utility that checks that the user object has any administrator
    permissions
    """
    return (
        user.has_perm('gym.manage_gym')
        or user.has_perm('gym.manage_gyms')
        or user.has_perm('gym.gym_trainer')
    )


def holds_gym_permission(user, *codenames: str) -> bool:
    """
    Whether the user holds any of the given gym permissions, directly or
    through a group. Superusers hold all of them.

    Unlike has_perm this also works for deactivated accounts.
    """
    if user.is_superuser:
        return True

    return Permission.objects.filter(
        Q(user=user) | Q(group__user=user),
        content_type__app_label='gym',
        codename__in=codenames,
    ).exists()


def holds_permissions_beyond(target, actor, exclude_app: str | None = None) -> bool:
    """
    Whether the target holds any permission the actor doesn't, directly or
    through a group (e.g. exercise editors). Superusers hold all of them.

    Permissions of exclude_app are ignored, for callers that check those roles
    themselves. Unlike has_perm this also works for deactivated accounts.
    """
    if actor.is_superuser:
        return False

    if target.is_superuser:
        return True

    actor_permissions = Permission.objects.filter(Q(user=actor) | Q(group__user=actor))
    target_permissions = Permission.objects.filter(Q(user=target) | Q(group__user=target))
    if exclude_app:
        target_permissions = target_permissions.exclude(content_type__app_label=exclude_app)
    return target_permissions.exclude(pk__in=actor_permissions).exists()


def outranks(actor, target) -> bool:
    """
    Whether the actor has more gym privileges than the target, needed for
    actions that hand over the target's account (password, email)

    - superusers outrank everybody
    - general managers outrank everybody except other general managers
    - managers only outrank accounts without any gym role and without
      permissions they don't hold themselves
    """
    if actor.is_superuser:
        return True

    if holds_gym_permission(target, 'manage_gyms'):
        return False

    if actor.has_perm('gym.manage_gyms'):
        return True

    return not holds_gym_permission(
        target, 'manage_gym', 'gym_trainer'
    ) and not holds_permissions_beyond(target, actor)


def may_change_activation(actor, target) -> bool:
    """
    Whether the actor may deactivate or reactivate the target's account

    - superusers and general managers can (de)activate every account
    - managers can't (de)activate general managers, superusers or accounts
      with permissions outside the gym they don't hold themselves
    - trainers only (de)activate accounts without any gym role and without
      permissions they don't hold themselves
    """
    if actor.has_perm('gym.manage_gyms'):
        return True

    if actor.has_perm('gym.manage_gym'):
        return not holds_gym_permission(target, 'manage_gyms') and not holds_permissions_beyond(
            target, actor, exclude_app='gym'
        )

    return not holds_gym_permission(
        target, 'manage_gyms', 'manage_gym', 'gym_trainer'
    ) and not holds_permissions_beyond(target, actor)


def get_permission_list(user):
    """
    Calculate available user permissions

    This is needed because a user shouldn't be able to create or give another
    account with more permissions than himself.

    :param user: the user creating the account
    :return: a list of permissions
    """

    form_group_permission = ['user', 'trainer']

    if user.has_perm('gym.manage_gym'):
        form_group_permission.append('admin')

    if user.has_perm('gym.manage_gyms'):
        form_group_permission.append('admin')
        form_group_permission.append('manager')

    return form_group_permission


def create_missing_gym_configs() -> int:
    """
    Create the missing admin configs for gym admins and trainers and the
    missing user configs for gym members. Users without a gym are skipped.
    Returns the number created
    """
    # wger
    from wger.gym.models import (
        GymAdminConfig,
        GymUserConfig,
    )

    created = 0
    for user in User.objects.all():
        # Configs belong to a gym, global admins (and superusers) often have none
        if not user.userprofile.gym_id:
            continue

        if is_any_gym_admin(user):
            try:
                user.gymadminconfig
            except ObjectDoesNotExist:
                config = GymAdminConfig()
                config.user = user
                config.gym = user.userprofile.gym
                config.save()
                created += 1

        else:
            try:
                user.gymuserconfig
            except ObjectDoesNotExist:
                config = GymUserConfig()
                config.user = user
                config.gym = user.userprofile.gym
                config.save()
                created += 1

    return created
