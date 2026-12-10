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
from argparse import ArgumentParser

# Django
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand

# wger
from wger.core.thumbnails import (
    allowed_signatures,
    format_signature,
    prune_thumbnails,
)


class Command(BaseCommand):
    """
    Delete thumbnail files whose alias is no longer configured.

    When `THUMBNAIL_ALIASES` is changed (e.g. an alias is removed or its size
    changed), easy-thumbnails leaves the old generated files on storage
    forever. This command walks the configured default storage (local FS, S3,
    etc.) and removes any thumbnail file that does not match a currently
    configured alias. Originals are never touched.
    """

    help = (
        'Delete thumbnail files whose alias is no longer present in '
        'THUMBNAIL_ALIASES. Runs as a dry-run by default; pass --delete to '
        'actually remove files.'
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            '--delete',
            action='store_true',
            default=False,
            help='Actually delete files. Without this flag, only reports what would be removed.',
        )
        parser.add_argument(
            '--path',
            default='',
            help=(
                'Subdirectory in the storage backend to scan (e.g. "ingredients"). '
                'Defaults to the storage root.'
            ),
        )

    def handle(self, **options) -> None:
        delete: bool = options['delete']
        start_path: str = options['path']

        allowed = allowed_signatures()
        self.stdout.write(
            f'Allowed thumbnail signatures ({len(allowed)}): '
            + ', '.join(sorted(format_signature(s) for s in allowed))
        )
        self.stdout.write(f'Storage: {default_storage.__class__.__name__}')
        self.stdout.write(f'Scanning: {start_path or "<root>"}')
        self.stdout.write(f'Mode: {"DELETE" if delete else "dry-run"}')
        self.stdout.write('')

        result = prune_thumbnails(start_path, delete)
        for full_name, exc in result.failed:
            self.stderr.write(f'Failed to delete {full_name}: {exc}')

        gb = result.removed_bytes / (1024**3)
        verb = 'Deleted' if delete else 'Would delete'
        self.stdout.write('')
        self.stdout.write(f'{verb}: {result.removed_count} files ({gb:.2f} GB)')
        self.stdout.write(f'Kept:    {result.kept_count} thumbnails matching current aliases')
        if not delete and result.removed_count:
            self.stdout.write('')
            self.stdout.write('Re-run with --delete to remove these files.')
