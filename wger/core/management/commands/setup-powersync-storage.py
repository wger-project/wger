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

# Django
from django.conf import settings
from django.core.management.base import BaseCommand

# wger
from wger.core.powersync_storage import (
    StorageSetupSkipped,
    bootstrap_storage,
    get_storage_target,
)


class Command(BaseCommand):
    """
    Bootstrap the PowerSync bucket storage in the wger Postgres database (idempotent).

    PowerSync needs its own dedicated user and schema inside the Postgres database
    to store its sync state. This command makes sure the database side matches by
    reading PS_STORAGE_PG_URI and creating/updating the role and schema.

    No-op if:

    * ``PS_STORAGE_PG_URI`` is unset (PowerSync not used).
    * The wger database isn't Postgres (PowerSync requires this backend).

    Safe to re-run on existing or fresh databases.
    """

    help = (
        'Idempotently bootstrap the PowerSync storage user and schema in '
        'the wger Postgres database. Reads connection details from '
        'PS_STORAGE_PG_URI. No-op if PowerSync is not configured.'
    )

    DEFAULT_SCHEMA = 'powersync'

    def add_arguments(self, parser):
        parser.add_argument(
            '--schema',
            default=self.DEFAULT_SCHEMA,
            help=f'Schema name to create (default: {self.DEFAULT_SCHEMA}).',
        )

    def handle(self, *args, **options):
        try:
            target = get_storage_target(
                getattr(settings, 'PS_STORAGE_PG_URI', ''),
                settings.DATABASES['default'],
            )
        except StorageSetupSkipped as e:
            style = {'error': self.style.ERROR, 'warning': self.style.WARNING}
            self.stdout.write(style.get(e.level, str)(str(e)))
            return

        schema = options['schema']
        bootstrap_storage(target, schema)

        self.stdout.write(
            self.style.SUCCESS(
                f"PowerSync storage ready: role '{target.user}', schema '{schema}' "
                f"in '{target.database}'."
            )
        )
