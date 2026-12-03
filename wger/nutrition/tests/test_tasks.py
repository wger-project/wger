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
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

# Standard Library
import datetime
import tempfile
from pathlib import Path
from unittest import mock
from unittest.mock import (
    ANY,
    MagicMock,
    patch,
)

# Django
from django.conf import settings
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.utils import timezone

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.nutrition import tasks
from wger.nutrition.models import Ingredient
from wger.nutrition.sync import (
    fetch_ingredient_image,
    logger,
)
from wger.utils.constants import (
    DOWNLOAD_INGREDIENT_OFF,
    DOWNLOAD_INGREDIENT_WGER,
)
from wger.utils.requests import (
    WgerTimeoutSession,
    wger_headers,
    wger_request_timeout,
)


mock_off_response = {
    'image_front_url': 'https://images.openfoodfacts.org/images/products/00975957/front_en.5.400.jpg',
    'images': {
        'front_en': {
            'imgid': '12345',
        },
        '12345': {'uploader': 'Mr Foobar'},
    },
}

mock_off_response_no_front_url = {
    'images': {
        'front_en': {
            'imgid': '12345',
        },
        '12345': {'uploader': 'Mr Foobar'},
    },
}


class MockOffImageResponse:
    image_bytes = [0, 1, 2, 3]
    response = type('obj', (object,), {'content': b'mock_content'})()


class MockWgerApiResponse:
    def __init__(self):
        self.status_code = 200
        self.content = b'2000'

    @staticmethod
    def json():
        return {
            'count': 1,
            'next': None,
            'previous': None,
            'results': [
                {
                    'id': 1,
                    'uuid': '188324b5-587f-42d7-9abc-d2ca64c73d45',
                    'ingredient_id': '12345',
                    'ingredient_uuid': 'e9baa8bd-84fc-4756-8d90-5b9739b06cf8',
                    'image': 'http://localhost:8000/media/ingredients/1/188324b5-587f-42d7-9abc-d2ca64c73d45.jpg',
                    'created': '2023-03-15T23:20:10.969369+01:00',
                    'last_update': '2023-03-15T23:20:10.969369+01:00',
                    'size': 20179,
                    'width': 400,
                    'height': 166,
                    'license': 1,
                    'license_author': 'Tester McTest',
                    'license_author_url': 'https://example.com/editors/mcLovin',
                    'license_title': '',
                    'license_object_url': '',
                    'license_derivative_source_url': '',
                }
            ],
        }


class FetchIngredientImageTestCase(WgerTestCase):
    """
    Test fetching an ingredient image
    """

    @patch(
        'openfoodfacts.api.ProductResource.get',
        autospec=True,
    )
    @patch.object(
        logger,
        'info',
        autospec=True,
    )
    def test_source(self, mock_logger: MagicMock, mock_request: MagicMock):
        """
        Test that sources other than OFF are ignored
        """
        ingredient = Ingredient.objects.get(pk=1)
        ingredient.source_name = 'blabla'
        ingredient.save()

        with self.settings(
            TESTING=False,
            WGER_SETTINGS={
                'DOWNLOAD_INGREDIENTS_FROM': DOWNLOAD_INGREDIENT_OFF,
                'INGREDIENT_IMAGE_CHECK_INTERVAL': datetime.timedelta(days=5),
            },
        ):
            result = fetch_ingredient_image(1)

            # The log entry proves the TESTING guard was passed
            mock_logger.assert_any_call('Fetching image for ingredient 1')
            mock_request.assert_not_called()
            self.assertIsNone(result)

    @patch('openfoodfacts.api.ProductResource.get', autospec=True)
    @patch.object(logger, 'info', autospec=True)
    def test_download_off_setting(self, mock_logger: MagicMock, mock_request: MagicMock):
        """
        Test that no images are fetched if the appropriate setting is not set
        """
        with self.settings(
            TESTING=False,
            WGER_SETTINGS={
                'DOWNLOAD_INGREDIENTS_FROM': False,
                'INGREDIENT_IMAGE_CHECK_INTERVAL': datetime.timedelta(days=5),
            },
        ):
            result = fetch_ingredient_image(1)

            mock_logger.assert_any_call('No image backend configured, skipping...')
            mock_request.assert_not_called()
            self.assertIsNone(result)

    @patch('openfoodfacts.api.ProductResource.get', autospec=True)
    @patch('wger.nutrition.models.Image.from_json', autospec=True)
    @patch.object(logger, 'info', autospec=True)
    def test_last_new_image_date(
        self,
        mock_logger: MagicMock,
        mock_from_json: MagicMock,
        mock_request: MagicMock,
    ):
        """
        Test that no images are fetched if we already checked recently
        """
        last_checked = timezone.now() - datetime.timedelta(days=1)

        ingredient = Ingredient.objects.get(pk=1)
        ingredient.last_image_check = last_checked
        ingredient.save()

        with self.settings(
            TESTING=False,
            WGER_SETTINGS={
                'DOWNLOAD_INGREDIENTS_FROM': DOWNLOAD_INGREDIENT_OFF,
                'INGREDIENT_IMAGE_CHECK_INTERVAL': datetime.timedelta(days=5),
            },
        ):
            # Act
            result = fetch_ingredient_image(1)
            ingredient.refresh_from_db()

            # Assert
            mock_from_json.assert_not_called()
            mock_logger.assert_not_called()
            mock_request.assert_not_called()
            self.assertIsNone(result)
            self.assertEqual(ingredient.last_image_check, last_checked)

    @patch('wger.nutrition.sync.download_image', return_value=MockOffImageResponse, autospec=True)
    @patch('openfoodfacts.api.ProductResource.get', return_value=mock_off_response, autospec=True)
    @patch('wger.nutrition.models.Image.from_json', autospec=True)
    @patch.object(logger, 'info', autospec=True)
    def test_old_last_image_check_date(
        self,
        mock_logger: MagicMock,
        mock_from_json: MagicMock,
        mock_request: MagicMock,
        mock_download_image: MagicMock,
    ):
        """
        Test that images are fetched if we checked a long time ago
        """
        ingredient = Ingredient.objects.get(pk=1)
        ingredient.last_image_check = timezone.now() - datetime.timedelta(days=200)
        ingredient.save()

        with self.settings(
            TESTING=False,
            WGER_SETTINGS={
                'DOWNLOAD_INGREDIENTS_FROM': DOWNLOAD_INGREDIENT_OFF,
                'INGREDIENT_IMAGE_CHECK_INTERVAL': datetime.timedelta(days=5),
            },
        ):
            # Act
            result = fetch_ingredient_image(1)
            ingredient.refresh_from_db()

            # Assert
            mock_from_json.assert_called()
            self.assertIsInstance(
                mock_download_image.call_args.kwargs['session'], WgerTimeoutSession
            )
            mock_download_image.assert_called_with(
                'https://images.openfoodfacts.org/images/products/00975957/front_en.5.400.jpg',
                return_struct=True,
                session=ANY,
            )
            mock_logger.assert_any_call('Fetching image for ingredient 1')
            mock_request.assert_called_with(
                ANY,
                '1234567890987654321',
                fields=['images', 'image_front_url'],
            )

            self.assertIsNone(result)
            self.assertAlmostEqual(
                ingredient.last_image_check, timezone.now(), delta=datetime.timedelta(seconds=1)
            )

    @patch('wger.nutrition.sync.download_image', autospec=True, return_value=MockOffImageResponse)
    @patch(
        'openfoodfacts.api.ProductResource.get',
        autospec=True,
        return_value=mock_off_response_no_front_url,
    )
    @patch('wger.nutrition.models.Image.from_json', autospec=True)
    @patch.object(logger, 'info', autospec=True)
    def test_update_handle_no_front_url_key(
        self,
        mock_logger: MagicMock,
        mock_from_json: MagicMock,
        mock_request: MagicMock,
        mock_download_image: MagicMock,
    ):
        """
        Properly handles case where OFF response does not contain the 'image_front_url' key
        """
        ingredient = Ingredient.objects.get(pk=1)
        ingredient.last_image_check = None
        ingredient.save()

        with self.settings(
            TESTING=False,
            WGER_SETTINGS={'DOWNLOAD_INGREDIENTS_FROM': DOWNLOAD_INGREDIENT_OFF},
        ):
            # Act
            result = fetch_ingredient_image(1)
            ingredient.refresh_from_db()

            # Assert
            mock_logger.assert_called()
            mock_from_json.assert_not_called()
            mock_download_image.assert_not_called()
            mock_request.assert_called()

            self.assertIsNone(result)
            self.assertAlmostEqual(
                ingredient.last_image_check, timezone.now(), delta=datetime.timedelta(seconds=1)
            )

    @patch('wger.nutrition.sync.download_image', return_value=MockOffImageResponse, autospec=True)
    @patch('openfoodfacts.api.ProductResource.get', return_value=mock_off_response, autospec=True)
    @patch('wger.nutrition.models.Image.from_json', autospec=True)
    @patch.object(logger, 'info', autospec=True)
    def test_download_ingredient_off(
        self,
        mock_logger: MagicMock,
        mock_from_json: MagicMock,
        mock_request: MagicMock,
        mock_download_image: MagicMock,
    ):
        """
        Test that the image is correctly downloaded

        While this way of testing is fragile and depends on what exactly (and when)
        things are logged, it seems to work. Also, directly mocking the logger
        object could probably be done better
        """

        with self.settings(
            WGER_SETTINGS={'DOWNLOAD_INGREDIENTS_FROM': DOWNLOAD_INGREDIENT_OFF},
            TESTING=False,
        ):
            # Act
            result = fetch_ingredient_image(1)

            # Assert
            # print(mock_request.mock_calls)
            mock_request.assert_called_with(
                ANY,
                '1234567890987654321',
                fields=['images', 'image_front_url'],
            )
            mock_download_image.assert_called_with(
                'https://images.openfoodfacts.org/images/products/00975957/front_en.5.400.jpg',
                return_struct=True,
                session=ANY,
            )
            mock_logger.assert_any_call('Fetching image for ingredient 1')
            mock_logger.assert_any_call(
                'Trying to fetch image from OFF for "Test ingredient 1" '
                '(7908c204-907f-4b1e-ad4e-f482e9769ade)'
            )
            mock_logger.assert_any_call('Image successfully saved')
            mock_from_json.assert_called()

            self.assertIsNone(result)

    @patch('requests.get', return_value=MockWgerApiResponse(), autospec=True)
    @patch('wger.nutrition.models.Image.from_json', autospec=True)
    @patch.object(logger, 'info', autospec=True)
    def test_download_ingredient_wger(
        self,
        mock_logger: MagicMock,
        mock_from_json: MagicMock,
        mock_request: MagicMock,
    ):
        """
        Test that the image is correctly downloaded

        While this way of testing is fragile and depends on what exactly (and when)
        things are logged, it seems to work. Also, directly mocking the logger
        object could probably be done better
        """

        with self.settings(
            WGER_SETTINGS={'DOWNLOAD_INGREDIENTS_FROM': DOWNLOAD_INGREDIENT_WGER}, TESTING=False
        ):
            # Act
            result = fetch_ingredient_image(1)

            # Assert
            mock_logger.assert_any_call('Fetching image for ingredient 1')
            mock_logger.assert_any_call(
                'Trying to fetch image from WGER for Test ingredient 1 (UUID: '
                '7908c204-907f-4b1e-ad4e-f482e9769ade)'
            )
            mock_request.assert_any_call(
                'https://wger.de/api/v2/ingredient-image/?ingredient__uuid=7908c204-907f-4b1e-ad4e-f482e9769ade',
                headers=wger_headers(),
                timeout=wger_request_timeout(),
            )
            mock_request.assert_any_call(
                'http://localhost:8000/media/ingredients/1/188324b5-587f-42d7-9abc-d2ca64c73d45.jpg',
                headers=wger_headers(),
                timeout=wger_request_timeout(),
            )
            mock_from_json.assert_called()
            self.assertIsNone(result)


class NutritionTasksTestCase(SimpleTestCase):
    """
    Tests that the nutrition tasks call their sync and export functions
    """

    @mock.patch('wger.nutrition.tasks.fetch_ingredient_image')
    def test_fetch_ingredient_image_task(self, fetch):
        """The task fetches the image of the given ingredient"""
        tasks.fetch_ingredient_image_task(42)
        fetch.assert_called_once_with(42)

    @mock.patch('wger.nutrition.tasks.download_ingredient_images')
    def test_fetch_all_ingredient_images_task(self, download):
        """The task downloads the images of all ingredients"""
        tasks.fetch_all_ingredient_images_task()
        download.assert_called_once_with(tasks.logger.info)

    @mock.patch('wger.nutrition.tasks.export_ingredient_dump')
    def test_export_ingredients_dump_task(self, export):
        """The task exports the ingredient dump"""
        tasks.export_ingredients_dump_task()
        export.assert_called_once_with(tasks.logger.info)

    @mock.patch('wger.nutrition.tasks.call_command')
    def test_sync_off_daily_delta(self, call_command):
        """The task imports the daily Open Food Facts delta"""
        tasks.sync_off_daily_delta()
        call_command.assert_called_once_with('import-off-products', '--delta-updates')


@mock.patch('wger.nutrition.tasks.sync_all_ingredients_chunked_task')
@mock.patch('wger.nutrition.tasks.sync_ingredients_from_dump')
@mock.patch('wger.nutrition.tasks.download_ingredient_dump')
@mock.patch('wger.nutrition.tasks.check_min_server_version')
class SyncIngredientsBulkOrApiTaskTestCase(SimpleTestCase):
    """
    Tests the choice between the bulk dump and the API sync
    """

    def make_dump(self) -> Path:
        with tempfile.NamedTemporaryFile(suffix='.jsonl.gz', delete=False) as dump:
            return Path(dump.name)

    def test_dump_is_imported_and_removed(self, check, download, sync_dump, api_sync):
        """An available dump is imported and deleted afterwards, the API sync is not started"""
        dump = self.make_dump()
        download.return_value = dump

        tasks.sync_ingredients_bulk_or_api_task()

        check.assert_called_once_with(settings.WGER_SETTINGS['WGER_INSTANCE'])
        sync_dump.assert_called_once_with(tasks.logger.info, dump)
        self.assertFalse(dump.exists())
        api_sync.delay.assert_not_called()

    def test_dump_is_removed_when_the_import_fails(self, check, download, sync_dump, api_sync):
        """A failing import still deletes the downloaded dump"""
        dump = self.make_dump()
        download.return_value = dump
        sync_dump.side_effect = ValueError('broken line')

        with self.assertRaises(ValueError):
            tasks.sync_ingredients_bulk_or_api_task()

        self.assertFalse(dump.exists())

    def test_missing_dump_falls_back_to_the_api(self, check, download, sync_dump, api_sync):
        """Without a dump on the remote server the chunked API sync is queued"""
        download.side_effect = FileNotFoundError

        tasks.sync_ingredients_bulk_or_api_task()

        sync_dump.assert_not_called()
        api_sync.delay.assert_called_once_with()

    def test_incompatible_server_syncs_nothing(self, check, download, sync_dump, api_sync):
        """An incompatible remote server is logged and nothing is synced"""
        check.side_effect = CommandError('too old')

        with self.assertLogs('wger.nutrition.tasks', 'ERROR'):
            tasks.sync_ingredients_bulk_or_api_task()

        download.assert_not_called()
        api_sync.delay.assert_not_called()


class NutritionPeriodicTasksTestCase(SimpleTestCase):
    """
    Tests the registration of the periodic nutrition tasks
    """

    flags = {
        'SYNC_INGREDIENTS_CELERY': tasks.sync_ingredients_bulk_or_api_task,
        'EXPORT_INGREDIENTS_BULK_CELERY': tasks.export_ingredients_dump_task,
        'SYNC_OFF_DAILY_DELTA_CELERY': tasks.sync_off_daily_delta,
    }

    def setup(self, enabled: set) -> mock.Mock:
        sender = mock.Mock()
        values = {flag: flag in enabled for flag in self.flags}
        with mock.patch.dict(settings.WGER_SETTINGS, values):
            tasks.setup_periodic_tasks(sender)
        return sender

    def test_periodic_tasks_follow_the_settings(self):
        """Each periodic task is registered only if its setting is enabled"""
        for flag, task in self.flags.items():
            with self.subTest(flag=flag):
                sender = self.setup({flag})
                sender.add_periodic_task.assert_called_once()
                self.assertEqual(sender.add_periodic_task.call_args.args[1].task, task.name)

        self.setup(set()).add_periodic_task.assert_not_called()

    def test_schedules(self):
        """The sync runs monthly on a day every month has, the export on the 1st and 15th"""
        sender = self.setup(set(self.flags))
        schedules = {
            call.args[1].task: call.args[0] for call in sender.add_periodic_task.call_args_list
        }

        sync = schedules[tasks.sync_ingredients_bulk_or_api_task.name]
        self.assertEqual(len(sync.day_of_month), 1)
        self.assertLessEqual(max(sync.day_of_month), 28)
        export = schedules[tasks.export_ingredients_dump_task.name]
        self.assertEqual(export.day_of_month, {1, 15})
        delta = schedules[tasks.sync_off_daily_delta.name]
        self.assertEqual(len(delta.day_of_month), 31)
