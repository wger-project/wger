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
import os
import tempfile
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

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.nutrition.consts import (
    OFF_FULL_DUMP_URL,
    SyncMode,
)
from wger.nutrition.dumps import MissingIngredients
from wger.nutrition.management.products import ImportProductCommand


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


class SyncIngredientsCommandTestCase(SimpleTestCase):
    """
    Tests the sync-ingredients command
    """

    module = import_module('wger.nutrition.management.commands.sync-ingredients')
    base_module = import_module('wger.core.management.wger_command')

    def test_invalid_since_is_refused(self):
        """An impossible --since date is rejected before any sync starts"""
        with (
            mock.patch.object(self.module, 'check_min_server_version'),
            mock.patch.object(self.base_module, 'check_min_server_version'),
            mock.patch.object(self.module, 'sync_ingredients') as sync,
        ):
            with self.assertRaisesMessage(CommandError, 'is not a valid ISO-8601'):
                call_command('sync-ingredients', '--since', '2026-02-30', stdout=StringIO())

        sync.assert_not_called()


class ImportUsdaProductsCommandTestCase(WgerTestCase):
    """
    Tests the import-usda-products command
    """

    module = import_module('wger.nutrition.management.commands.import-usda-products')

    def run_command(self, lines: list[str], *args) -> tuple[dict, str]:
        """Runs the command on a dataset with the given lines, nothing is downloaded"""
        mocks = {}
        out = StringIO()
        with tempfile.TemporaryDirectory() as folder:
            dataset = os.path.join(folder, 'foods.json')
            with open(dataset, 'w') as f:
                f.writelines(lines)

            with (
                mock.patch.object(ImportProductCommand, 'download_file') as mocks['download'],
                mock.patch.object(
                    ImportProductCommand, 'process_ingredient', autospec=True
                ) as mocks['process'],
                mock.patch.object(ImportProductCommand, 'save_bucket') as mocks['save'],
                mock.patch.object(self.module, 'extract_first_file') as mocks['extract'],
                mock.patch.object(self.module, 'extract_info_from_usda') as mocks['info'],
            ):
                mocks['extract'].return_value = (dataset, True)
                mocks['info'].side_effect = self.extract_info
                call_command('import-usda-products', '--folder', folder, *args, stdout=out)
                mocks['folder'] = folder
        return mocks, out.getvalue()

    @staticmethod
    def extract_info(data: dict, language_id: int):
        if 'broken' in data:
            raise KeyError('description')
        return f'ingredient {data["fdcId"]}'

    def test_dataset_is_downloaded_and_extracted(self):
        """The dataset URL is built from --dataset and the archive extracted in the folder"""
        mocks, _ = self.run_command([], '--dataset', 'foods.zip')

        zip_path = os.path.join(mocks['folder'], 'foods.zip')
        mocks['download'].assert_called_once_with(
            'https://fdc.nal.usda.gov/fdc-datasets/foods.zip', zip_path
        )
        mocks['extract'].assert_called_once_with(zip_path, mocks['folder'])

    def test_products_are_processed(self):
        """Every product line is processed, broken ones skipped, the last bucket saved"""
        lines = [
            '{"BrandedFoods": [\n',
            '{"fdcId": 1},\n',
            '{"fdcId": \n',
            '{"broken": true},\n',
            '{"fdcId": 2}\n',
            '}\n',
        ]

        mocks, output = self.run_command(lines)

        processed = [call.args[1] for call in mocks['process'].call_args_list]
        self.assertEqual(processed, ['ingredient 1', 'ingredient 2'])
        mocks['save'].assert_called_once_with()
        self.assertIn('Error while decoding JSON', output)
        self.assertIn("'skipped': 1", output)

    def test_modes(self):
        """The default mode is update, --set-mode insert switches to insert"""
        for args, mode in (((), SyncMode.UPDATE), (('--set-mode', 'insert'), SyncMode.INSERT)):
            with self.subTest(mode=mode):
                mocks, _ = self.run_command(['{"fdcId": 1}\n'], *args)

                self.assertEqual(mocks['process'].call_args.args[0].mode, mode)


class FindDeletedOffProductsCommandTestCase(SimpleTestCase):
    """
    Tests the find-deleted-off-products command
    """

    module = import_module('wger.nutrition.management.commands.find-deleted-off-products')

    def test_dump_is_scanned_and_compared(self):
        """The dump in the folder is scanned and its codes compared with the local ingredients"""
        out = StringIO()
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(ImportProductCommand, 'download_file') as mock_download,
            mock.patch.object(self.module, 'local_off_ingredients') as mock_local,
            mock.patch.object(self.module, 'scan_off_dump_codes') as mock_scan,
            mock.patch.object(self.module, 'find_missing_ingredients') as mock_missing,
        ):
            mock_local.return_value.count.return_value = 7
            mock_scan.return_value = ({'1', '2'}, 3)
            mock_missing.return_value = MissingIngredients(total=4, orphaned=1, in_use=3)

            call_command('find-deleted-off-products', '--folder', folder, stdout=out)

            dump_path = os.path.join(folder, os.path.basename(OFF_FULL_DUMP_URL))
            mock_download.assert_called_once_with(OFF_FULL_DUMP_URL, dump_path)
            mock_scan.assert_called_once_with(dump_path)
            mock_missing.assert_called_once_with(mock_local.return_value, {'1', '2'})

        output = out.getvalue()
        for line in (
            '* ingredients in local db: 7',
            '* ingredients in OFF db: 2',
            '* missing (total): 4',
            '* missing (orphaned): 1',
            '* missing (in use): 3',
            '* parse errors: 3',
        ):
            self.assertIn(line, output)
