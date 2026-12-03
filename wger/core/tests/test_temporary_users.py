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

# Standard Library
import datetime
import random
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.management import call_command
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone

# Third Party
from rest_framework.settings import api_settings

# wger
from wger.core.demo import (
    create_demo_entries,
    create_temporary_user,
)
from wger.core.tests.base_testcase import WgerTestCase
from wger.manager.models import (
    Day,
    Routine,
    WorkoutLog,
)
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.nutrition.models import (
    LogItem,
    Meal,
    NutritionPlan,
)


class DemoUserTestCase(WgerTestCase):
    """
    Tests the demo user
    """

    @staticmethod
    def count_temp_users():
        """
        Counts the number of temporary users
        """
        return User.objects.filter(userprofile__is_temporary=1).count()

    @mock.patch(
        'wger.software.views.fetch_github_stats',
        return_value={'nr_users': 1, 'nr_exercises': 1, 'nr_ingredients': 1, 'nr_stars': 1},
    )
    def test_anonymous_request_creates_no_session(self, mock_stats):
        """
        Reading a public page without logging in creates no session row
        """
        before = Session.objects.count()

        response = self.client.get(reverse('software:features'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Session.objects.count(), before)

    def test_demo_data_no_guest_account(self):
        """
        Tests that the helper function creates demo data (workout, etc.)
        for the demo users
        """
        with self.settings(
            WGER_SETTINGS={
                'USE_RECAPTCHA': True,
                'ALLOW_REGISTRATION': True,
                'ALLOW_GUEST_USERS': False,
                'MASTODON': False,
                'MIN_ACCOUNT_AGE_TO_TRUST': 21,
            }
        ):
            self.assertEqual(self.count_temp_users(), 1)
            self.client.get(reverse('core:dashboard'))
            self.assertEqual(self.count_temp_users(), 1)
            self.client.get(reverse('core:user:demo-entries'))
            self.assertEqual(self.count_temp_users(), 1)

    def test_demo_data_guest_account(self):
        """
        Tests that the helper function creates demo data (workout, etc.)
        for the demo users
        """
        self.client.get(reverse('core:dashboard'))
        self.assertEqual(self.count_temp_users(), 2)
        user = User.objects.get(pk=User.objects.latest('id').id)
        self.assertEqual(user.userprofile.is_temporary, True)
        self.assertEqual(Routine.objects.filter(user=user).count(), 0)

        self.client.get(reverse('core:user:demo-entries'))

        # Routine
        self.assertEqual(Routine.objects.filter(user=user).count(), 4)
        self.assertGreater(Day.objects.filter(routine__user=user).count(), 5)
        logs = WorkoutLog.objects.filter(user=user)
        self.assertTrue(logs.exists())
        self.assertFalse(logs.filter(date__gt=timezone.now()).exists())
        self.assertFalse(
            logs.filter(date__lt=timezone.now() - datetime.timedelta(weeks=8, days=1)).exists()
        )

        # Nutrition
        self.assertEqual(NutritionPlan.objects.filter(user=user).count(), 5)
        self.assertEqual(Meal.objects.filter(plan__user=user).count(), 20)
        self.assertEqual(LogItem.objects.filter(plan__user=user).count(), 5 * 30 * 3)

        # Body weight
        self.assertEqual(Measurement.body_weight_for(user).count(), 40)

        # Other measurements
        self.assertEqual(Category.objects.filter(user=user, is_official=False).count(), 4)
        self.assertEqual(
            Measurement.objects.filter(category__user=user, category__is_official=False).count(),
            4 * 10,
        )

    def test_demo_entries_are_throttled_per_ip(self):
        """
        Requests without a session above the demo_entries rate create neither
        a guest account nor demo data and still redirect to the dashboard
        """
        cache.clear()
        self.addCleanup(cache.clear)
        url = reverse('core:user:demo-entries')
        before = self.count_temp_users()

        with (
            mock.patch.dict(api_settings.DEFAULT_THROTTLE_RATES, {'demo_entries': '2/day'}),
            mock.patch('wger.core.views.misc.create_demo_entries') as create_entries,
        ):
            responses = [self.client_class().get(url) for _ in range(3)]

        self.assertEqual(create_entries.call_count, 2)
        self.assertEqual(self.count_temp_users(), before + 2)
        for response in responses:
            self.assertRedirects(response, reverse('core:dashboard'), fetch_redirect_response=False)

    def test_demo_data_body_weight(self):
        """
        Tests that the helper function that creates demo data does not filter out
        existing dates for the weight entries
        """
        self.client.get(reverse('core:dashboard'))
        self.assertEqual(self.count_temp_users(), 2)
        user = User.objects.get(pk=4)

        category = Category.get_or_create_body_weight(user, unit='kg')
        temp = []
        for i in range(1, 5):
            creation_date = timezone.now() - datetime.timedelta(days=i)
            entry = Measurement(
                category=category,
                value=80 + 0.5 * i + random.randint(1, 3),
                date=creation_date,
            )
            temp.append(entry)
        Measurement.objects.bulk_create(temp)
        create_demo_entries(user)

        # Body weight
        self.assertEqual(Measurement.body_weight_for(user).count(), 44)

    def test_demo_user(self):
        """
        Tests that temporary users are automatically created when visiting
        URLs that need a user present
        """

        self.assertEqual(self.count_temp_users(), 1)

        # These pages should not create a user
        self.client.get(reverse('software:about-us'))
        self.assertEqual(self.count_temp_users(), 1)

        self.client.get(reverse('exercise:exercise:overview'))
        self.assertEqual(self.count_temp_users(), 1)

        self.client.get(reverse('nutrition:ingredient:list'))
        self.assertEqual(self.count_temp_users(), 1)

        self.user_logout()
        self.client.get(reverse('manager:routine:overview'))
        self.assertEqual(self.count_temp_users(), 1)

        self.user_logout()
        reverse('weight:overview')
        self.assertEqual(self.count_temp_users(), 1)

        self.user_logout()
        self.client.get(reverse('nutrition:plan:overview'))
        self.assertEqual(self.count_temp_users(), 1)

        # This page will create one
        self.client.get(reverse('core:dashboard'))
        self.assertEqual(self.count_temp_users(), 2)

        # The new user is automatically logged in, so no new user is created
        # after the first visit
        self.client.get(reverse('core:dashboard'))
        self.assertEqual(self.count_temp_users(), 2)

    def test_demo_user_notice(self):
        """
        Tests that demo users see a notice on every page
        """
        demo_notice_text = 'You are using a guest account'
        self.user_login('demo')
        self.assertContains(self.client.get(reverse('core:dashboard')), demo_notice_text)
        self.assertContains(self.client.get(reverse('manager:routine:overview')), demo_notice_text)
        self.assertContains(
            self.client.get(reverse('exercise:exercise:overview')), demo_notice_text
        )
        self.assertContains(self.client.get(reverse('nutrition:plan:overview')), demo_notice_text)
        self.assertContains(self.client.get(reverse('software:about-us')), demo_notice_text)

    def test_command_delete_old_users(self):
        """
        Tests that old demo users are deleted by the management command
        """

        request = HttpRequest()

        # Create some new demo users
        for i in range(0, 15):
            create_temporary_user(request)
        User.objects.filter().update(date_joined='2013-01-01 00:00+01:00')

        # These ones keep the date_joined field
        create_temporary_user(request)
        create_temporary_user(request)

        # Check and delete
        self.assertEqual(self.count_temp_users(), 18)
        call_command('delete-temp-users')
        self.assertEqual(self.count_temp_users(), 2)

    def test_temporary_user_deleted_on_logout(self):
        """
        Logging out a temporary user must delete the account
        """
        before = self.count_temp_users()
        temp_user = create_temporary_user(HttpRequest())
        self.assertEqual(self.count_temp_users(), before + 1)

        self.client.force_login(temp_user)
        self.client.post(reverse('account_logout'))

        self.assertFalse(User.objects.filter(pk=temp_user.pk).exists())
        self.assertEqual(self.count_temp_users(), before)

    def test_regular_user_kept_on_logout(self):
        """
        Logging out a regular (non-temporary) user must not delete the account.
        """
        regular = User.objects.get(username='admin')
        self.assertFalse(regular.userprofile.is_temporary)

        self.client.force_login(regular)
        self.client.post(reverse('account_logout'))

        self.assertTrue(User.objects.filter(pk=regular.pk).exists())

    def test_get_does_not_log_out(self):
        """
        A GET to the logout URL keeps the user logged in and the temporary account intact
        """
        temp_user = create_temporary_user(HttpRequest())
        self.client.force_login(temp_user)

        self.client.get(reverse('account_logout'))

        self.assertTrue(User.objects.filter(pk=temp_user.pk).exists())
        self.assertEqual(self.client.session.get('_auth_user_id'), str(temp_user.pk))

    def test_get_shows_confirmation(self):
        """
        A GET to the logout URL shows a confirmation page with a POST form
        """
        admin = User.objects.get(username='admin')
        self.client.force_login(admin)

        response = self.client.get(reverse('account_logout'))

        self.assertContains(response, 'method="post"')
        self.assertEqual(self.client.session.get('_auth_user_id'), str(admin.pk))
