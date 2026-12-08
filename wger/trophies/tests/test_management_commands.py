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
from io import StringIO
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.trophies.models import Trophy
from wger.trophies.services.statistics import UserStatisticsService
from wger.trophies.services.trophy import TrophyService


class RecalculateStatisticsCommandTestCase(WgerTestCase):
    """
    Tests the recalculate_statistics command
    """

    def run_command(self, *args) -> str:
        out = StringIO()
        call_command('recalculate_statistics', *args, stdout=out, stderr=StringIO())
        return out.getvalue()

    def test_option_is_required(self):
        """Without --user or --all the command refuses"""
        with self.assertRaises(CommandError):
            self.run_command()

    def test_unknown_user_is_refused(self):
        """An unknown username is an error"""
        with self.assertRaisesMessage(CommandError, 'does not exist'):
            self.run_command('--user', 'nobody')

    @mock.patch.object(UserStatisticsService, 'update_statistics')
    def test_single_user(self, update):
        """--user recalculates the statistics of that user"""
        self.run_command('--user', 'admin')
        update.assert_called_once_with(User.objects.get(username='admin'))

    @mock.patch.object(UserStatisticsService, 'update_statistics_for_users')
    def test_all_users(self, update_for_users):
        """--all recalculates every user and reports processed users and errors"""
        users = list(User.objects.order_by('pk')[:2])
        update_for_users.return_value = [(users[0], None), (users[1], RuntimeError('boom'))]

        output = self.run_command('--all')

        self.assertEqual(
            list(update_for_users.call_args.args[0].order_by('pk')),
            list(User.objects.order_by('pk')),
        )
        self.assertIn('Processed: 1', output)
        self.assertIn('Errors: 1', output)
        self.assertIn(f'Error processing {users[1].username}: boom', output)

    @mock.patch.object(UserStatisticsService, 'update_statistics_for_users', return_value=[])
    @mock.patch.object(TrophyService, 'get_active_users')
    def test_active_users_only(self, get_active_users, update_for_users):
        """--all --active-only recalculates only the active users"""
        get_active_users.return_value = User.objects.filter(username='admin')

        self.run_command('--all', '--active-only')

        update_for_users.assert_called_once_with(get_active_users.return_value)


class EvaluateTrophiesCommandTestCase(WgerTestCase):
    """
    Tests the evaluate_trophies command
    """

    def run_command(self, *args) -> str:
        out = StringIO()
        call_command('evaluate_trophies', *args, stdout=out)
        return out.getvalue()

    def test_option_is_required(self):
        """Without --user, --trophy or --all the command refuses"""
        with self.assertRaises(CommandError):
            self.run_command()

    def test_force_reevaluate_is_not_offered(self):
        """--force-reevaluate is not an option of the command"""
        with self.assertRaisesMessage(CommandError, 'unrecognized arguments: --force-reevaluate'):
            self.run_command('--all', '--force-reevaluate')

    def test_unknown_user_and_trophy_are_refused(self):
        """An unknown username or trophy ID is an error"""
        with self.assertRaisesMessage(CommandError, 'does not exist'):
            self.run_command('--user', 'nobody')

        missing_id = Trophy.objects.order_by('-pk').first().pk + 1
        with self.assertRaisesMessage(CommandError, 'does not exist'):
            self.run_command('--trophy', str(missing_id))

    @mock.patch.object(TrophyService, 'evaluate_all_trophies', return_value=[])
    def test_single_user(self, evaluate):
        """--user evaluates the unearned trophies of that user"""
        self.run_command('--user', 'admin')
        evaluate.assert_called_once_with(User.objects.get(username='admin'))

    @mock.patch.object(
        TrophyService,
        'reevaluate_trophies',
        return_value={'users_checked': 3, 'trophies_awarded': 2},
    )
    def test_single_trophy(self, reevaluate):
        """--trophy re-evaluates that trophy for the active users"""
        trophy = Trophy.objects.first()

        output = self.run_command('--trophy', str(trophy.pk))

        reevaluate.assert_called_once_with(trophy_ids=[trophy.pk], user_ids=None)
        self.assertIn('Users checked: 3', output)
        self.assertIn('Trophies awarded: 2', output)

    @mock.patch.object(
        TrophyService,
        'reevaluate_trophies',
        return_value={'users_checked': 0, 'trophies_awarded': 0},
    )
    def test_all_trophies(self, reevaluate):
        """--all re-evaluates every trophy for the active users"""
        self.run_command('--all')
        reevaluate.assert_called_once_with(trophy_ids=None, user_ids=None)
