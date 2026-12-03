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
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError

# wger
from wger.core.tests.base_testcase import WgerTestCase


class ClearCacheCommandTestCase(WgerTestCase):
    """
    Tests the clear-cache command
    """

    def test_clear_all_empties_the_cache(self):
        """--clear-all removes every cached entry"""
        cache.set('some-key', 'value')

        call_command('clear-cache', '--clear-all')

        self.assertIsNone(cache.get('some-key'))

    def test_without_option_nothing_is_cleared(self):
        """Without an option the command refuses and keeps the cache"""
        cache.set('some-key', 'value')

        with self.assertRaises(CommandError):
            call_command('clear-cache')

        self.assertEqual(cache.get('some-key'), 'value')


class UpdateUserCacheCommandTestCase(WgerTestCase):
    """
    Tests the update-user-cache command
    """

    module = import_module('wger.core.management.commands.update-user-cache')

    def test_last_activity_is_stored_for_every_user(self):
        """Every user's cache gets the last activity computed by the helper"""

        def last_activity(user):
            return datetime.date(2024, 1, 1) + datetime.timedelta(days=user.pk)

        with (
            mock.patch.object(self.module, 'get_user_last_activity', side_effect=last_activity),
            mock.patch('sys.stdout', new_callable=StringIO),
        ):
            call_command('update-user-cache')

        for user in User.objects.select_related('usercache'):
            self.assertEqual(user.usercache.last_activity, last_activity(user))
