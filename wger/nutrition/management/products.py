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
import json
import logging
import os
import tempfile
from collections import Counter
from gzip import GzipFile
from json import JSONDecodeError
from typing import Optional

# Django
from django.core.management.base import BaseCommand

# Third Party
import requests
from tqdm import tqdm

# wger
from wger.nutrition.consts import SyncMode
from wger.nutrition.dataclasses import IngredientData
from wger.nutrition.models import Ingredient
from wger.utils.requests import (
    wger_headers,
    wger_request_timeout,
)


logger = logging.getLogger(__name__)


class ImportProductCommand(BaseCommand):
    """
    Import an Open Food facts Dump
    """

    mode = SyncMode.UPDATE
    bulk_update_bucket: list[Ingredient]
    bulk_size = 500
    counter: Counter

    help = "Don't run this command directly. Use either import-off-products or import-usda-products"

    def __init__(self, stdout=None, stderr=None, no_color=False, force_color=False):
        super().__init__(stdout, stderr, no_color, force_color)
        self.counter = Counter()
        self.bulk_update_bucket = []

    def add_arguments(self, parser):
        parser.add_argument(
            '--set-mode',
            action='store',
            default='update',
            dest='mode',
            type=str,
            help=(
                'Script mode, "insert" or "update". Insert will insert the ingredients as new '
                'entries in the database, while update will try to update them if they are '
                'already present. Default: update'
            ),
        )

        parser.add_argument(
            '--folder',
            action='store',
            default='',
            dest='folder',
            type=str,
            help=(
                'Controls whether to use a temporary folder created by python (the default) or '
                'the path provided for storing the downloaded dataset. If there are already '
                'downloaded or extracted files here, they will be used instead of fetching them '
                'again.'
            ),
        )

    def handle(self, **options):
        raise NotImplementedError('Do not run this command on its own!')

    def process_ingredient(self, ingredient_data: IngredientData):
        #
        # Add entries as new products
        ingredient_data.clean_name()
        if self.mode == SyncMode.INSERT:
            self.bulk_update_bucket.append(Ingredient(**ingredient_data.dict()))
            if len(self.bulk_update_bucket) >= self.bulk_size:
                self.save_bucket()

        # Update existing entries
        else:
            try:
                # Update an existing product (look-up key is the code) or create a new
                # one. While this might not be the most efficient query (there will always
                # be a SELECT first), it's ok because this script is run very rarely.
                obj, created = Ingredient.objects.update_or_create(
                    remote_id=ingredient_data.remote_id,
                    defaults=ingredient_data.dict(),
                )
                obj.update_or_create_serving_unit_from_off(ingredient_data)

                if created:
                    self.counter['new'] += 1
                    # self.stdout.write('-> added to the database')
                else:
                    self.counter['edited'] += 1
                    # self.stdout.write('-> updated')

            except Exception as e:
                self.stdout.write(f'--> Error while performing update_or_create: {e}')
                self.stdout.write(repr(ingredient_data))
                self.counter['error'] += 1

    def save_bucket(self):
        """
        Insert the collected ingredients. Call it once more after the last
        product, a partly filled bucket is only written here.
        """
        if not self.bulk_update_bucket:
            return

        try:
            Ingredient.objects.bulk_create(self.bulk_update_bucket)
            self.stdout.write('***** Bulk adding products *****')
            self.counter['new'] += len(self.bulk_update_bucket)
        except Exception as e:
            self.stdout.write(f'--> Error while saving the product bucket: {e}')
            self.stdout.write('--> Saving individually')

            # Try saving the ingredients individually as most will be correct
            for ingredient in self.bulk_update_bucket:
                try:
                    ingredient.save()
                    self.counter['new'] += 1
                except Exception as e:
                    self.stdout.write(f'--> Error while saving the product individually: {e}')
                    self.counter['error'] += 1

        self.bulk_update_bucket = []

    def get_download_folder(self, folder: str) -> tuple[str, Optional[tempfile.TemporaryDirectory]]:
        if folder:
            tmp_folder = None
            download_folder = folder

            # Check whether the folder exists
            if not os.path.exists(download_folder):
                self.stdout.write(self.style.ERROR(f'Folder {download_folder} does not exist!'))
                raise Exception('Folder does not exist')
        else:
            tmp_folder = tempfile.TemporaryDirectory()
            download_folder = tmp_folder.name

        self.stdout.write(f'Using folder {download_folder} for storing downloaded files')
        return download_folder, tmp_folder

    def iterate_gz_file_contents(self, path: str, languages: list[str]):
        with GzipFile(path, 'rb') as gzid:
            for line in gzid:
                try:
                    product = json.loads(line)
                    if product.get('lang') not in languages:
                        continue
                    yield product
                except JSONDecodeError:
                    self.stdout.write(' Error parsing and/or filtering  json record, skipping')
                    continue

    def download_file(self, url: str, destination: str) -> None:
        if os.path.exists(destination):
            self.stdout.write(f'File already downloaded at {destination}')
            return

        self.stdout.write(f'Downloading {url}... (this may take a while)')
        response = requests.get(
            url, stream=True, headers=wger_headers(), timeout=wger_request_timeout()
        )
        response.raise_for_status()
        total_size = int(response.headers.get('content-length', 0))

        with open(destination, 'wb') as fid:
            with tqdm(total=total_size, unit='B', unit_scale=True, desc='Downloading') as pbar:
                for chunk in response.iter_content(chunk_size=50 * 1024):
                    fid.write(chunk)
                    pbar.update(len(chunk))
