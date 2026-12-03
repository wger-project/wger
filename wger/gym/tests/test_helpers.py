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

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.helpers import (
    create_missing_gym_configs,
    is_any_gym_admin,
)
from wger.gym.models import (
    GymAdminConfig,
    GymUserConfig,
)


class CreateMissingGymConfigsTestCase(WgerTestCase):
    """
    Tests creating the missing gym configurations
    """

    def setUp(self):
        super().setUp()
        create_missing_gym_configs()

    def test_complete_data_creates_nothing(self):
        """When every user has a config, nothing is created"""
        counts = GymAdminConfig.objects.count(), GymUserConfig.objects.count()

        self.assertEqual(create_missing_gym_configs(), 0)
        self.assertEqual((GymAdminConfig.objects.count(), GymUserConfig.objects.count()), counts)

    def test_missing_member_config_is_created(self):
        """A member of a gym gets a user config for the gym of the profile"""
        user = GymUserConfig.objects.first().user
        user.gymuserconfig.delete()

        self.assertEqual(create_missing_gym_configs(), 1)

        config = GymUserConfig.objects.get(user=user)
        self.assertEqual(config.gym, user.userprofile.gym)
        self.assertFalse(GymAdminConfig.objects.filter(user=user).exists())

    def test_missing_admin_config_is_created(self):
        """A gym admin or trainer gets an admin config instead of a user config"""
        user = GymAdminConfig.objects.first().user
        self.assertTrue(is_any_gym_admin(user))
        user.gymadminconfig.delete()

        self.assertEqual(create_missing_gym_configs(), 1)

        config = GymAdminConfig.objects.get(user=user)
        self.assertEqual(config.gym, user.userprofile.gym)
        self.assertFalse(GymUserConfig.objects.filter(user=user).exists())

    def test_user_without_gym_gets_no_config(self):
        """A user who is not a gym member gets no config"""
        user = GymUserConfig.objects.first().user
        user.gymuserconfig.delete()
        user.userprofile.gym = None
        user.userprofile.save()

        self.assertEqual(create_missing_gym_configs(), 0)
        self.assertFalse(GymUserConfig.objects.filter(user=user).exists())

    def test_admins_without_gym_get_no_config(self):
        """Superusers and global managers without a gym are skipped, the others processed"""
        User.objects.create_superuser('super', 'super@example.com', 'x')
        manager = User.objects.create_user('manager', 'manager@example.com', 'x')
        manager.user_permissions.add(Permission.objects.get(codename='manage_gyms'))
        member = GymUserConfig.objects.first().user
        member.gymuserconfig.delete()

        self.assertEqual(create_missing_gym_configs(), 1)

        self.assertTrue(GymUserConfig.objects.filter(user=member).exists())
        for username in ('super', 'manager'):
            self.assertFalse(GymAdminConfig.objects.filter(user__username=username).exists())
