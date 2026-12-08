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
from unittest import mock

# Django
from django.core.management import call_command
from django.test import SimpleTestCase


class GymUserConfigCommandTestCase(SimpleTestCase):
    """
    Tests the gym-user-config command
    """

    module = import_module('wger.gym.management.commands.gym-user-config')

    def test_creates_missing_configs(self):
        """The command creates the missing configurations"""
        with mock.patch.object(self.module, 'create_missing_gym_configs') as mock_create:
            call_command('gym-user-config')

        mock_create.assert_called_once_with()
