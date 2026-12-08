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
from dataclasses import replace

# Django
from django.db import connection
from django.test import (
    SimpleTestCase,
    TestCase,
)

# wger
from wger.core.powersync_storage import (
    StorageSetupSkipped,
    StorageTarget,
    bootstrap_storage,
    get_storage_target,
)
from wger.core.tests.base_testcase import requires_postgres


POSTGRES_DB = {'ENGINE': 'django.db.backends.postgresql', 'NAME': 'wger'}


class GetStorageTargetTestCase(SimpleTestCase):
    """
    Tests reading and checking the PowerSync storage URI
    """

    def assert_skipped(self, uri: str, level: str, db_settings: dict = POSTGRES_DB) -> str:
        with self.assertRaises(StorageSetupSkipped) as cm:
            get_storage_target(uri, db_settings)
        self.assertEqual(cm.exception.level, level)
        return str(cm.exception)

    def test_valid_uri(self):
        """User, password and database are read from the URI"""
        self.assertEqual(
            get_storage_target('postgresql://ps:secret@db:5432/wger', POSTGRES_DB),
            StorageTarget(user='ps', password='secret', database='wger'),
        )

    def test_unset_uri(self):
        """An empty or blank URI skips the setup quietly"""
        for uri in ('', '  ', None):
            with self.subTest(uri=uri):
                self.assert_skipped(uri, 'info')

    def test_incomplete_uri(self):
        """A URI without password or database is an error"""
        for uri in ('postgresql://ps@db:5432/wger', 'postgresql://ps:secret@db:5432/'):
            with self.subTest(uri=uri):
                self.assert_skipped(uri, 'error')

    def test_other_database_backend(self):
        """Without Postgres the setup is skipped with a warning"""
        self.assert_skipped(
            'postgresql://ps:secret@db:5432/wger',
            'warning',
            {'ENGINE': 'django.db.backends.sqlite3', 'NAME': 'wger'},
        )

    def test_other_database(self):
        """A URI for another database than wger's is an error naming both"""
        message = self.assert_skipped('postgresql://ps:secret@db:5432/powersync', 'error')

        self.assertIn("'powersync'", message)
        self.assertIn("'wger'", message)


@requires_postgres
class BootstrapStorageTestCase(TestCase):
    """
    Tests creating the PowerSync role and schema in PostgreSQL
    """

    def role_state(self) -> list:
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT r.rolcanlogin, n.nspname, a.rolpassword FROM pg_roles r '
                'JOIN pg_authid a ON a.oid = r.oid '
                'JOIN pg_namespace n ON n.nspowner = r.oid WHERE r.rolname = %s',
                ['ps_test_role'],
            )
            return cursor.fetchall()

    def test_bootstrap_creates_and_updates_the_role(self):
        """The first run creates a login role owning the schema, a second one sets the password"""
        target = StorageTarget(user='ps_test_role', password='secret', database='unused')

        bootstrap_storage(target, 'ps_test_schema')
        [(can_login, schema, first_password)] = self.role_state()
        self.assertTrue(can_login)
        self.assertEqual(schema, 'ps_test_schema')

        bootstrap_storage(replace(target, password='changed'), 'ps_test_schema')
        [(can_login, schema, second_password)] = self.role_state()
        self.assertTrue(can_login)
        self.assertEqual(schema, 'ps_test_schema')
        self.assertTrue(second_password != first_password, 'password was not updated')
