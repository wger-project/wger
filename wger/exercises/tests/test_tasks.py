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
from django.conf import settings
from django.test import SimpleTestCase

# wger
from wger.exercises import tasks


class ExerciseTasksTestCase(SimpleTestCase):
    """
    Tests that the exercise tasks call their sync and cache functions
    """

    def test_sync_exercises_task_syncs_in_dependency_order(self):
        """The reference data is synced before the exercises, deleted entries last"""
        names = (
            'sync_languages',
            'sync_licenses',
            'sync_categories',
            'sync_muscles',
            'sync_equipment',
            'sync_exercises',
            'handle_deleted_entries',
        )
        manager = mock.Mock()
        with mock.patch.multiple(tasks, **{name: mock.DEFAULT for name in names}) as mocks:
            for name in names:
                manager.attach_mock(mocks[name], name)
            tasks.sync_exercises_task()

        self.assertEqual(
            manager.mock_calls,
            [getattr(mock.call, name)(tasks.logger.info) for name in names],
        )

    @mock.patch('wger.exercises.tasks.download_exercise_images')
    def test_sync_images_task(self, download):
        """The image task downloads the exercise images"""
        tasks.sync_images_task()
        download.assert_called_once_with(tasks.logger.info)

    @mock.patch('wger.exercises.tasks.download_exercise_videos')
    def test_sync_videos_task(self, download):
        """The video task downloads the exercise videos"""
        tasks.sync_videos_task()
        download.assert_called_once_with(tasks.logger.info)

    @mock.patch('wger.exercises.tasks.cache_api_exercises')
    def test_cache_api_exercises_task_passes_the_force_setting(self, cache_api_exercises):
        """The cache task forces the update only if the setting says so"""
        for force in (False, True):
            with self.subTest(force=force):
                cache_api_exercises.reset_mock()
                with mock.patch.dict(
                    settings.WGER_SETTINGS, {'CACHE_API_EXERCISES_CELERY_FORCE_UPDATE': force}
                ):
                    tasks.cache_api_exercises_task()
                cache_api_exercises.assert_called_once_with(tasks.logger.info, force)

    def test_periodic_tasks_follow_the_settings(self):
        """Each periodic task is registered only if its setting is enabled"""
        flags = {
            'SYNC_EXERCISES_CELERY': tasks.sync_exercises_task,
            'SYNC_EXERCISE_IMAGES_CELERY': tasks.sync_images_task,
            'SYNC_EXERCISE_VIDEOS_CELERY': tasks.sync_videos_task,
            'CACHE_API_EXERCISES_CELERY': tasks.cache_api_exercises_task,
        }
        for enabled in flags:
            with self.subTest(enabled=enabled):
                sender = mock.Mock()
                values = {flag: flag == enabled for flag in flags}
                with mock.patch.dict(settings.WGER_SETTINGS, values):
                    tasks.setup_periodic_tasks(sender)

                sender.add_periodic_task.assert_called_once()
                signature = sender.add_periodic_task.call_args.args[1]
                self.assertEqual(signature.task, flags[enabled].name)

        sender = mock.Mock()
        with mock.patch.dict(settings.WGER_SETTINGS, dict.fromkeys(flags, False)):
            tasks.setup_periodic_tasks(sender)
        sender.add_periodic_task.assert_not_called()
