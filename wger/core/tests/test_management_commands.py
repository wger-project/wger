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
import datetime
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import (
    SimpleTestCase,
    override_settings,
)

# wger
from wger.core.powersync_storage import (
    StorageSetupSkipped,
    StorageTarget,
)
from wger.core.tests.base_testcase import WgerTestCase
from wger.core.thumbnails import PruneResult


class ClearCacheCommandTestCase(WgerTestCase):
    """
    Tests the clear-cache command
    """

    def test_clear_all_empties_the_cache(self):
        """--clear-all removes every cached entry"""
        cache.set('some-key', 'value')

        call_command('clear-cache', '--clear-all')

        self.assertIsNone(cache.get('some-key'))

    def test_without_option_nothing_is_cleared(self):
        """Without an option the command refuses and keeps the cache"""
        cache.set('some-key', 'value')

        with self.assertRaises(CommandError):
            call_command('clear-cache')

        self.assertEqual(cache.get('some-key'), 'value')


class UpdateUserCacheCommandTestCase(WgerTestCase):
    """
    Tests the update-user-cache command
    """

    module = import_module('wger.core.management.commands.update-user-cache')

    def test_last_activity_is_stored_for_every_user(self):
        """Every user's cache gets the last activity computed by the helper"""

        def last_activity(user):
            return datetime.date(2024, 1, 1) + datetime.timedelta(days=user.pk)

        with (
            mock.patch.object(self.module, 'get_user_last_activity', side_effect=last_activity),
            mock.patch('sys.stdout', new_callable=StringIO),
        ):
            call_command('update-user-cache')

        for user in User.objects.select_related('usercache'):
            self.assertEqual(user.usercache.last_activity, last_activity(user))


class PruneThumbnailsCommandTestCase(WgerTestCase):
    """
    Tests the prune-thumbnails command
    """

    module = import_module('wger.core.management.commands.prune-thumbnails')

    def run_command(self, *args, result=None) -> tuple[mock.MagicMock, str, str]:
        out, err = StringIO(), StringIO()
        with mock.patch.object(self.module, 'prune_thumbnails') as mock_prune:
            mock_prune.return_value = result or PruneResult()
            call_command('prune-thumbnails', *args, stdout=out, stderr=err)
        return mock_prune, out.getvalue(), err.getvalue()

    def test_defaults_to_dry_run_on_the_storage_root(self):
        """Without options the whole storage is scanned without deleting"""
        mock_prune, output, _ = self.run_command(result=PruneResult(removed_count=2))

        mock_prune.assert_called_once_with('', False)
        self.assertIn('Would delete: 2 files', output)
        self.assertIn('Re-run with --delete', output)

    def test_options_are_passed_on(self):
        """--path and --delete are passed to prune_thumbnails"""
        mock_prune, output, _ = self.run_command(
            '--path',
            'ingredients',
            '--delete',
            result=PruneResult(removed_count=2),
        )

        mock_prune.assert_called_once_with('ingredients', True)
        self.assertIn('Deleted: 2 files', output)
        self.assertNotIn('Re-run with --delete', output)

    def test_failed_deletes_go_to_stderr(self):
        """Every file that could not be deleted is reported on stderr"""
        result = PruneResult(removed_count=1, failed=[('a.jpg.1x1.jpg', OSError('read-only'))])

        _, _, err = self.run_command('--delete', result=result)

        self.assertIn('Failed to delete a.jpg.1x1.jpg: read-only', err)


class SetupPowersyncStorageCommandTestCase(SimpleTestCase):
    """
    Tests the setup-powersync-storage command
    """

    module = import_module('wger.core.management.commands.setup-powersync-storage')
    target = StorageTarget(user='ps', password='secret', database='wger')

    def run_command(self, *args, skipped=None) -> tuple[mock.MagicMock, mock.MagicMock, str]:
        out = StringIO()
        with (
            mock.patch.object(self.module, 'get_storage_target') as mock_target,
            mock.patch.object(self.module, 'bootstrap_storage') as mock_bootstrap,
        ):
            mock_target.return_value = self.target
            mock_target.side_effect = skipped
            call_command('setup-powersync-storage', *args, stdout=out)
        return mock_target, mock_bootstrap, out.getvalue()

    @override_settings(PS_STORAGE_PG_URI='postgresql://ps:secret@db/wger')
    def test_bootstraps_the_target(self):
        """The URI and the wger database are checked, then the default schema is set up"""
        mock_target, mock_bootstrap, output = self.run_command()

        mock_target.assert_called_once_with(
            'postgresql://ps:secret@db/wger',
            settings.DATABASES['default'],
        )
        mock_bootstrap.assert_called_once_with(self.target, 'powersync')
        self.assertIn("PowerSync storage ready: role 'ps', schema 'powersync'", output)

    def test_schema_option(self):
        """--schema is passed on"""
        _, mock_bootstrap, _ = self.run_command('--schema', 'sync')

        mock_bootstrap.assert_called_once_with(self.target, 'sync')

    def test_skipped_setup(self):
        """When the setup is skipped, the reason is shown and nothing is set up"""
        _, mock_bootstrap, output = self.run_command(
            skipped=StorageSetupSkipped('URI incomplete', 'error')
        )

        mock_bootstrap.assert_not_called()
        self.assertIn('URI incomplete', output)


class SetSiteUrlCommandTestCase(SimpleTestCase):
    """
    Tests the set-site-url command
    """

    module = import_module('wger.core.management.commands.set-site-url')

    def setUp(self):
        patcher = mock.patch.object(self.module, 'update_site_from_url')
        self.mock_update = patcher.start()
        self.addCleanup(patcher.stop)

    @override_settings(SITE_URL='https://fit.example.org')
    def test_site_url_is_set(self):
        """SITE_URL is passed on and the domain shown"""
        self.mock_update.return_value = 'fit.example.org'
        out = StringIO()

        call_command('set-site-url', stdout=out)

        self.mock_update.assert_called_once_with('https://fit.example.org')
        self.assertIn('Set site URL to fit.example.org', out.getvalue())

    @override_settings(SITE_URL='')
    def test_empty_site_url(self):
        """Without SITE_URL the site is not changed"""
        call_command('set-site-url')

        self.mock_update.assert_not_called()

    @override_settings(SITE_URL='not a url')
    def test_invalid_site_url(self):
        """An invalid SITE_URL fails the command"""
        self.mock_update.side_effect = ValidationError('invalid')

        with self.assertRaisesMessage(CommandError, 'Please set a valid URL for SITE_URL'):
            call_command('set-site-url')


class GenerateJwtKeysCommandTestCase(SimpleTestCase):
    """
    Tests the generate-jwt-keys command
    """

    module = import_module('wger.core.management.commands.generate-jwt-keys')

    def run_command(self, *args) -> tuple[mock.MagicMock, str]:
        out = StringIO()
        with mock.patch.object(self.module, 'generate_jwt_keys') as mock_generate:
            mock_generate.return_value = ('private-b64', 'public-b64')
            call_command('generate-jwt-keys', *args, stdout=out)
        return mock_generate, out.getvalue()

    def test_defaults(self):
        """Without options the key ID is wger and the size 2048 bits"""
        mock_generate, output = self.run_command()

        mock_generate.assert_called_once_with('wger', 2048)
        self.assertIn('JWT_PRIVATE_KEY=private-b64\n', output)
        self.assertIn('JWT_PUBLIC_KEY=public-b64\n', output)

    def test_options_are_passed_on(self):
        """--kid and --key-size are passed on"""
        mock_generate, _ = self.run_command('--kid', 'prod', '--key-size', '4096')

        mock_generate.assert_called_once_with('prod', 4096)
