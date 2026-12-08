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
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.core.management import call_command

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.manager.models import Routine


class ResetRoutineCacheCommandTestCase(WgerTestCase):
    """
    Tests the reset-routine-cache command
    """

    module = import_module('wger.manager.management.commands.reset-routine-cache')

    def test_cache_is_reset_for_every_routine(self):
        """The cache of every routine is reset"""
        with mock.patch.object(self.module, 'reset_routine_cache') as reset:
            call_command('reset-routine-cache', stdout=StringIO(), stderr=StringIO())

        self.assertEqual(
            sorted(call.args[0].pk for call in reset.call_args_list),
            sorted(Routine.objects.values_list('pk', flat=True)),
        )
