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
from unittest.mock import (
    MagicMock,
    patch,
)

# Django
from django.core.management import call_command
from django.test import SimpleTestCase

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.exercises.models import (
    Exercise,
    Translation,
)


class TestSyncManagementCommands(SimpleTestCase):
    @patch('wger.core.management.wger_command.check_min_server_version')
    @patch('wger.exercises.sync.handle_deleted_entries')
    @patch('wger.exercises.sync.sync_muscles')
    @patch('wger.exercises.sync.sync_languages')
    @patch('wger.exercises.sync.sync_exercises')
    @patch('wger.exercises.sync.sync_equipment')
    @patch('wger.exercises.sync.sync_categories')
    @patch('wger.exercises.sync.sync_licenses')
    def test_sync_exercises(
        self,
        mock_sync_licenses: MagicMock,
        mock_sync_categories: MagicMock,
        mock_sync_equipment: MagicMock,
        mock_sync_exercises: MagicMock,
        mock_sync_languages: MagicMock,
        mock_sync_muscles: MagicMock,
        mock_delete_entries: MagicMock,
        mock_check_min_version: MagicMock,
    ):
        call_command('sync-exercises')

        mock_check_min_version.assert_called()

        mock_sync_licenses.assert_called()
        mock_sync_categories.assert_called()
        mock_sync_equipment.assert_called()
        mock_sync_exercises.assert_called()
        mock_sync_languages.assert_called()
        mock_sync_muscles.assert_called()
        mock_delete_entries.assert_called()

    @patch('wger.core.management.wger_command.check_min_server_version')
    @patch('wger.exercises.sync.download_exercise_images')
    def test_download_exercise_images(self, mock_download_exercise_images, mock_check_min_version):
        call_command('download-exercise-images')

        mock_check_min_version.assert_called()
        mock_download_exercise_images.assert_called()

    @patch('wger.core.management.wger_command.check_min_server_version')
    @patch('wger.exercises.sync.download_exercise_videos')
    def test_download_exercise_videos(self, mock_download_exercise_videos, mock_check_min_version):
        call_command('download-exercise-videos')

        mock_check_min_version.assert_called()
        mock_download_exercise_videos.assert_called()


class WarmupExerciseApiCacheCommandTestCase(WgerTestCase):
    """
    Tests the warmup-exercise-api-cache command
    """

    module = import_module('wger.exercises.management.commands.warmup-exercise-api-cache')

    def run_command(self, *args):
        with patch.object(self.module, 'cache_exercise') as cache_exercise:
            call_command('warmup-exercise-api-cache', *args, stdout=StringIO())
        return cache_exercise

    def test_all_exercises_are_cached(self):
        """Without --exercise-id every exercise with translations is cached, not forced"""
        cache_exercise = self.run_command()

        self.assertEqual(
            sorted(call.args[0].pk for call in cache_exercise.call_args_list),
            sorted(Exercise.with_translations.values_list('pk', flat=True)),
        )
        self.assertTrue(all(call.args[1] is False for call in cache_exercise.call_args_list))

    def test_single_exercise_is_cached(self):
        """--exercise-id caches only that exercise, --force is passed on"""
        exercise = Exercise.with_translations.first()

        cache_exercise = self.run_command('--exercise-id', str(exercise.pk), '--force')

        cache_exercise.assert_called_once()
        self.assertEqual(cache_exercise.call_args.args[0], exercise)
        self.assertIs(cache_exercise.call_args.args[1], True)


class TestHealthCheckManagementCommands(WgerTestCase):
    def setUp(self):
        super().setUp()
        self.out = StringIO()

    def test_find_no_problems(self):
        call_command('exercises-health-check', stdout=self.out)
        self.assertEqual('', self.out.getvalue())

    def test_find_untranslated(self):
        Translation.objects.get(pk=1).delete()
        Translation.objects.get(pk=5).delete()

        call_command('exercises-health-check', stdout=self.out)
        self.assertIn(
            'Exercise acad3949-36fb-4481-9a72-be2ddae2bc05 has no translations!',
            self.out.getvalue(),
        )
        self.assertNotIn('-> deleted', self.out.getvalue())

    def test_fix_untranslated(self):
        # Exercise 1 has translations in two languages, both have to go
        Translation.objects.get(pk=1).delete()
        Translation.objects.get(pk=5).delete()

        call_command('exercises-health-check', '--delete-untranslated', stdout=self.out)
        self.assertIn('-> deleted', self.out.getvalue())
        self.assertRaises(Exercise.DoesNotExist, Exercise.objects.get, pk=1)

    def test_find_no_english_translation(self):
        Translation.objects.get(pk=1).delete()

        call_command('exercises-health-check', stdout=self.out)
        self.assertIn(
            'Exercise acad3949-36fb-4481-9a72-be2ddae2bc05 has no English translation!',
            self.out.getvalue(),
        )
        self.assertNotIn('-> deleted', self.out.getvalue())

    def test_fix_no_english_translation(self):
        Translation.objects.get(pk=1).delete()

        call_command('exercises-health-check', '--delete-no-english', stdout=self.out)
        self.assertIn('-> deleted', self.out.getvalue())
        self.assertRaises(Exercise.DoesNotExist, Exercise.objects.get, pk=1)

    def test_find_orphan_variation_single(self):
        """Variation group with 1 exercise is reported"""
        # Standard Library
        import uuid

        # Set one exercise to a unique variation group alone
        exercise = Exercise.objects.get(pk=5)
        group_uuid = uuid.uuid4()
        exercise.variation_group = group_uuid
        exercise.save()

        call_command('exercises-health-check', stdout=self.out)
        self.assertIn(f'Variation group {group_uuid} has only 1 exercise!', self.out.getvalue())

    def test_fix_orphan_variations(self):
        """--delete-orphan-variations cleans up single-exercise groups"""
        # Standard Library
        import uuid

        exercise = Exercise.objects.get(pk=5)
        group_uuid = uuid.uuid4()
        exercise.variation_group = group_uuid
        exercise.save()

        call_command('exercises-health-check', '--delete-orphan-variations', stdout=self.out)
        self.assertIn('-> cleaned up', self.out.getvalue())
        exercise.refresh_from_db()
        self.assertIsNone(exercise.variation_group)

    def test_healthy_variations_not_affected(self):
        """Variation groups with 2+ exercises are not reported"""

        call_command('exercises-health-check', stdout=self.out)
        self.assertNotIn('Variation', self.out.getvalue())
