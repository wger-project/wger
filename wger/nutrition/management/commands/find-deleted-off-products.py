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
import logging
import os

# wger
from wger.nutrition.consts import OFF_FULL_DUMP_URL
from wger.nutrition.dumps import (
    find_missing_ingredients,
    local_off_ingredients,
    scan_off_dump_codes,
)
from wger.nutrition.management.products import ImportProductCommand


logger = logging.getLogger(__name__)


class Command(ImportProductCommand):
    """
    Scan the full Open Food Facts JSONL dump and identify local OFF ingredients
    whose code no longer exists upstream (i.e. deleted at OFF).

    This command is intended to be an early warning system for deleted products,
    so that we can decide how to handle them. At the time of writing (April 2026)
    only a bit more than 1% of ingredients were deleted in the OFF database, and
    just over 100 of those where used in a meal item or were logged, so no further
    action is required.

    Example usage:
    * Download the dump to a temporary folder, scan it, print a summary:
        python manage.py find-deleted-off-products

    * Reuse an already-downloaded dump:
        python manage.py find-deleted-off-products --folder /tmp/off/
    """

    help = 'Identify local OFF ingredients that were deleted upstream'

    def add_arguments(self, parser):
        parser.add_argument(
            '--folder',
            action='store',
            default='',
            dest='folder',
            type=str,
            help=(
                'Folder that contains (or will receive) the downloaded OFF dump. '
                'If empty, a temporary folder is used and cleaned up afterwards.'
            ),
        )

    def handle(self, **options):
        self.stdout.write('Scanning Open Food Facts DB dump for deleted products')

        # Fetch local OFF entries
        off_qs = local_off_ingredients()
        local_count = off_qs.count()
        self.stdout.write(f' - {local_count} local OFF ingredient')

        # Download or locate the dump
        download_folder, tmp_folder = self.get_download_folder(options['folder'])
        file_path = os.path.join(download_folder, os.path.basename(OFF_FULL_DUMP_URL))
        self.download_file(OFF_FULL_DUMP_URL, file_path)

        # Process
        self.stdout.write('Reading dump and collecting product codes...')
        off_codes, parse_errors = scan_off_dump_codes(file_path)
        self.stdout.write(f' - {len(off_codes)} distinct codes in the dump')
        if parse_errors:
            self.stdout.write(f' - {parse_errors} lines could not be parsed')
        if tmp_folder:
            self.stdout.write(f'Removing temporary folder {download_folder}')
            tmp_folder.cleanup()

        missing = find_missing_ingredients(off_qs, off_codes)

        self.stdout.write('')
        self.stdout.write('Summary')
        self.stdout.write(f'* ingredients in local db: {local_count}')
        self.stdout.write(f'* ingredients in OFF db: {len(off_codes)}')
        self.stdout.write(f'* missing (total): {missing.total}')
        self.stdout.write(f'* missing (orphaned): {missing.orphaned}')
        self.stdout.write(f'* missing (in use): {missing.in_use}')
        self.stdout.write(f'* parse errors: {parse_errors}')

        self.stdout.write(self.style.SUCCESS('Finished!'))
