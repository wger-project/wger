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
import os
from dataclasses import dataclass
from gzip import GzipFile
from typing import Optional
from zipfile import ZipFile

# Django
from django.db.models import (
    Count,
    QuerySet,
)

# Third Party
from tqdm import tqdm

# wger
from wger.nutrition.models import (
    Ingredient,
    Source,
)


def extract_first_file(zip_file_path: str, folder: str) -> tuple[str, bool]:
    """
    Extract the first file of the archive into `folder`

    Returns the path and whether the file had to be extracted (False if it
    was already there).
    """
    with ZipFile(zip_file_path, 'r') as zip_ref:
        file_list = zip_ref.namelist()
        if not file_list:
            raise Exception('No files found in the ZIP archive')

        first_file = file_list[0]
        extracted_file_path = os.path.join(folder, first_file)
        if os.path.exists(extracted_file_path):
            return extracted_file_path, False

        return zip_ref.extract(first_file, path=folder), True


def parse_usda_line(line: str) -> Optional[dict]:
    """
    Decode one product line of a USDA dataset, None for the wrapping lines

    The file is almost JSONL: one product per line with a trailing comma,
    inside an object with a single list. Raises JSONDecodeError for broken lines.
    """
    if 'FoundationFoods' in line or 'BrandedFoods' in line:
        return None

    if line.strip() == '}':
        return None

    return json.loads(line.strip().strip(','))


@dataclass
class MissingIngredients:
    total: int
    orphaned: int
    in_use: int


def local_off_ingredients() -> QuerySet:
    """Local ingredients imported from Open Food Facts"""
    return Ingredient.objects.filter(
        source_name=Source.OPEN_FOOD_FACTS.value,
        remote_id__isnull=False,
    ).exclude(remote_id='')


def scan_off_dump_codes(file_path: str) -> tuple[set[str], int]:
    """
    Collect every product code from the gzipped Open Food Facts JSONL dump

    Returns (codes, parse_errors)
    """
    off_codes: set[str] = set()
    parse_errors = 0
    with GzipFile(file_path, 'rb') as gzid:
        for line in tqdm(gzid, unit=' lines', unit_scale=True, desc='Scanning dump'):
            try:
                product = json.loads(line)
            except json.JSONDecodeError:
                parse_errors += 1
                continue
            code = product.get('code')
            if code is not None:
                off_codes.add(str(code))

    return off_codes, parse_errors


def find_missing_ingredients(ingredients: QuerySet, off_codes: set[str]) -> MissingIngredients:
    """
    Count the ingredients whose remote_id is not in `off_codes`, split into
    the ones used in a meal or the diary and the orphaned ones
    """
    local_remote_ids = set(
        ingredients.values_list('remote_id', flat=True).iterator(chunk_size=50_000)
    )
    missing_ids = local_remote_ids - off_codes

    # Fetch details only for the (hopefully small) set of missing ones
    missing_qs = (
        ingredients.filter(remote_id__in=missing_ids)
        .annotate(
            meal_item_count=Count('mealitem', distinct=True),
            log_item_count=Count('logitem', distinct=True),
        )
        .order_by('pk')
    )

    in_use = 0
    orphaned = 0
    for ingredient in missing_qs.iterator():
        if ingredient.meal_item_count or ingredient.log_item_count:
            in_use += 1
        else:
            orphaned += 1

    return MissingIngredients(total=len(missing_ids), orphaned=orphaned, in_use=in_use)
