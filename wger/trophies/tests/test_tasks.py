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
from unittest import mock

# Django
from django.contrib.auth.models import User

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.trophies import tasks


class UserTrophyTasksTestCase(WgerTestCase):
    """
    Tests the per-user trophy and statistics tasks
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')

    @mock.patch('wger.trophies.tasks.TrophyService.evaluate_all_trophies', return_value=[])
    def test_evaluate_user_trophies_task(self, evaluate):
        """The task evaluates the trophies of the given user"""
        tasks.evaluate_user_trophies_task(self.user.id)
        evaluate.assert_called_once_with(self.user)

    @mock.patch('wger.trophies.tasks.UserStatisticsService.update_statistics')
    def test_update_user_statistics_task(self, update):
        """The task recalculates the statistics of the given user"""
        tasks.update_user_statistics_task(self.user.id)
        update.assert_called_once_with(self.user)

    @mock.patch('wger.trophies.tasks.UserStatisticsService.update_statistics')
    @mock.patch('wger.trophies.tasks.TrophyService.evaluate_all_trophies')
    def test_unknown_user_is_logged(self, evaluate, update):
        """A user that no longer exists is logged as a warning, nothing is evaluated"""
        missing_id = User.objects.order_by('-pk').first().pk + 1

        for task in (tasks.evaluate_user_trophies_task, tasks.update_user_statistics_task):
            with self.subTest(task=task.name):
                with self.assertLogs('wger.trophies.tasks', 'WARNING'):
                    task(missing_id)

        evaluate.assert_not_called()
        update.assert_not_called()

    @mock.patch(
        'wger.trophies.tasks.UserStatisticsService.update_statistics',
        side_effect=RuntimeError('boom'),
    )
    @mock.patch(
        'wger.trophies.tasks.TrophyService.evaluate_all_trophies',
        side_effect=RuntimeError('boom'),
    )
    def test_errors_are_logged_not_raised(self, evaluate, update):
        """An error in the service is logged, the task does not raise"""
        for task in (tasks.evaluate_user_trophies_task, tasks.update_user_statistics_task):
            with self.subTest(task=task.name):
                with self.assertLogs('wger.trophies.tasks', 'ERROR'):
                    task(self.user.id)


class AllUsersTasksTestCase(WgerTestCase):
    """
    Tests that the all-users tasks hand the active users to the service loops
    """

    @mock.patch(
        'wger.trophies.tasks.TrophyService.evaluate_trophies_for_users',
        return_value={'users_processed': 0, 'trophies_awarded': 0},
    )
    @mock.patch('wger.trophies.tasks.TrophyService.get_active_users')
    def test_evaluate_all_users_trophies_task(self, get_active_users, evaluate_for_users):
        """The task evaluates the trophies of the active users"""
        tasks.evaluate_all_users_trophies_task()
        evaluate_for_users.assert_called_once_with(get_active_users.return_value)

    @mock.patch('wger.trophies.tasks.UserStatisticsService.update_statistics_for_users')
    @mock.patch('wger.trophies.tasks.TrophyService.get_active_users')
    def test_recalculate_all_statistics_task(self, get_active_users, update_for_users):
        """The task recalculates the active users and logs how many worked"""
        users = list(User.objects.order_by('pk')[:3])
        update_for_users.return_value = iter(
            [(users[0], None), (users[1], RuntimeError('boom')), (users[2], None)]
        )

        with mock.patch.object(tasks.logger, 'info') as info:
            tasks.recalculate_all_statistics_task()

        update_for_users.assert_called_once_with(get_active_users.return_value)
        self.assertIn('processed 2 users', info.call_args.args[0])
