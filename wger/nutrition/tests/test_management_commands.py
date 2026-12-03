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
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import (
    SimpleTestCase,
    override_settings,
)


class DownloadIngredientImagesCommandTestCase(SimpleTestCase):
    """
    Tests the download-ingredient-images command
    """

    module = import_module('wger.nutrition.management.commands.download-ingredient-images')

    def run_command(self, *args):
        with mock.patch.object(self.module, 'download_ingredient_images') as download:
            call_command('download-ingredient-images', *args, stdout=StringIO())
        return download

    def test_downloads_from_the_given_url(self):
        """The images are downloaded from the URL passed with --remote-url"""
        download = self.run_command('--remote-url', 'https://example.com')

        download.assert_called_once()
        self.assertEqual(download.call_args.args[1], 'https://example.com')

    def test_default_url_is_the_configured_instance(self):
        """Without --remote-url the images come from the configured wger instance"""
        download = self.run_command()

        self.assertEqual(download.call_args.args[1], settings.WGER_SETTINGS['WGER_INSTANCE'])

    def test_invalid_url_is_refused(self):
        """An invalid URL stops the command before any download"""
        with mock.patch.object(self.module, 'download_ingredient_images') as download:
            with self.assertRaisesMessage(CommandError, 'Please enter a valid URL'):
                call_command('download-ingredient-images', '--remote-url', 'not a url')
        download.assert_not_called()

    @override_settings(MEDIA_ROOT='')
    def test_missing_media_root_is_refused(self):
        """Without MEDIA_ROOT the command stops before any download"""
        with mock.patch.object(self.module, 'download_ingredient_images') as download:
            with self.assertRaises(ImproperlyConfigured):
                call_command('download-ingredient-images', stdout=StringIO())
        download.assert_not_called()


class SyncIngredientsAsyncCommandTestCase(SimpleTestCase):
    """
    Tests the sync-ingredients-async command
    """

    module = import_module('wger.nutrition.management.commands.sync-ingredients-async')

    def test_checks_the_server_and_queues_the_sync(self):
        """The remote server version is checked, then the chunked sync is queued"""
        with (
            mock.patch.object(self.module, 'check_min_server_version') as check,
            mock.patch.object(self.module, 'sync_all_ingredients_chunked_task') as task,
        ):
            call_command('sync-ingredients-async', stdout=StringIO())

        check.assert_called_once_with(settings.WGER_SETTINGS['WGER_INSTANCE'])
        task.delay.assert_called_once_with()

    def test_incompatible_server_queues_nothing(self):
        """An incompatible remote server stops the command before the sync is queued"""
        with (
            mock.patch.object(
                self.module, 'check_min_server_version', side_effect=CommandError('too old')
            ),
            mock.patch.object(self.module, 'sync_all_ingredients_chunked_task') as task,
        ):
            with self.assertRaises(CommandError):
                call_command('sync-ingredients-async', stdout=StringIO())

        task.delay.assert_not_called()
