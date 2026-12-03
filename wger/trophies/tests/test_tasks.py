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
