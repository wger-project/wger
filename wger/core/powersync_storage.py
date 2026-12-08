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
from dataclasses import dataclass

# Django
from django.db import connection

# Third Party
import environ


@dataclass
class StorageTarget:
    user: str
    password: str
    database: str


class StorageSetupSkipped(Exception):
    """The storage setup can't or doesn't need to run, `level` is info, warning or error"""

    def __init__(self, message: str, level: str = 'info'):
        super().__init__(message)
        self.level = level


def get_storage_target(uri: str, db_settings: dict) -> StorageTarget:
    """
    Read the PowerSync storage role from PS_STORAGE_PG_URI and check that it
    points to the wger Postgres database
    """
    uri = (uri or '').strip()
    if not uri:
        raise StorageSetupSkipped('PS_STORAGE_PG_URI not set — skipping PowerSync storage setup.')

    parsed = environ.Env.db_url_config(uri)
    target = StorageTarget(
        user=parsed.get('USER'),
        password=parsed.get('PASSWORD'),
        database=parsed.get('NAME'),
    )
    if not (target.user and target.password and target.database):
        raise StorageSetupSkipped(
            'PS_STORAGE_PG_URI must include user, password, and database name. '
            'Skipping; fix the URI and re-run.',
            'error',
        )

    if 'postgresql' not in db_settings['ENGINE']:
        raise StorageSetupSkipped(
            'wger database is not Postgres; PowerSync requires Postgres. Skipping.',
            'warning',
        )

    wger_db = db_settings['NAME']
    if target.database != wger_db:
        raise StorageSetupSkipped(
            f"PS_STORAGE_PG_URI targets database '{target.database}' but Django is "
            f"connected to '{wger_db}'. Bootstrap that database manually: "
            'https://docs.powersync.com/configuration/powersync-service/self-hosted-instances#postgres-storage',
            'error',
        )

    return target


def bootstrap_storage(target: StorageTarget, schema: str) -> None:
    """
    Create or update the PowerSync role and its schema (idempotent)

    The DO-block uses Postgres' `format()` with `%I` (identifier) and `%L`
    (literal) escaping for fully safe interpolation server-side. The `%%` are
    escaped percent signs that survive psycopg's own `%s`-substitution pass.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            """
            DO $bootstrap$
            DECLARE
                user_name text := %s;
                user_pwd text := %s;
                schema_name text := %s;
                db_name text := current_database();
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = user_name) THEN
                    EXECUTE format('CREATE ROLE %%I LOGIN PASSWORD %%L', user_name, user_pwd);
                    RAISE NOTICE 'created role %%', user_name;
                ELSE
                    EXECUTE format(
                        'ALTER ROLE %%I WITH LOGIN PASSWORD %%L', user_name, user_pwd
                    );
                    RAISE NOTICE 'role %% already exists, password updated', user_name;
                END IF;

                EXECUTE format(
                    'CREATE SCHEMA IF NOT EXISTS %%I AUTHORIZATION %%I',
                    schema_name, user_name
                );
                EXECUTE format(
                    'GRANT CONNECT ON DATABASE %%I TO %%I',
                    db_name, user_name
                );
            END
            $bootstrap$;
            """,
            [target.user, target.password, schema],
        )
