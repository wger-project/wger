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
import gzip
import json
import os
import tempfile
from json import JSONDecodeError
from unittest import mock
from zipfile import ZipFile

# Django
from django.test import SimpleTestCase

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.nutrition.dumps import (
    MissingIngredients,
    extract_first_file,
    find_missing_ingredients,
    local_off_ingredients,
    parse_usda_line,
    scan_off_dump_codes,
)
from wger.nutrition.models import (
    Ingredient,
    LogItem,
    MealItem,
    Source,
)


OFF = Source.OPEN_FOOD_FACTS.value


class TempFolderMixin:
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name


class ExtractFirstFileTestCase(TempFolderMixin, SimpleTestCase):
    """
    Tests extracting the dataset from the USDA archive
    """

    def make_zip(self, files: dict) -> str:
        path = os.path.join(self.folder, 'dataset.zip')
        with ZipFile(path, 'w') as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return path

    def test_first_file_is_extracted(self):
        """Only the first file of the archive is extracted"""
        path = self.make_zip({'foods.json': 'first', 'other.json': 'second'})

        extracted_path, extracted = extract_first_file(path, self.folder)

        self.assertTrue(extracted)
        self.assertEqual(extracted_path, os.path.join(self.folder, 'foods.json'))
        with open(extracted_path) as f:
            self.assertEqual(f.read(), 'first')
        self.assertFalse(os.path.exists(os.path.join(self.folder, 'other.json')))

    def test_existing_file_is_reused(self):
        """An already extracted file is not overwritten"""
        path = self.make_zip({'foods.json': 'from archive'})
        with open(os.path.join(self.folder, 'foods.json'), 'w') as f:
            f.write('already there')

        extracted_path, extracted = extract_first_file(path, self.folder)

        self.assertFalse(extracted)
        with open(extracted_path) as f:
            self.assertEqual(f.read(), 'already there')

    def test_empty_archive(self):
        """An empty archive is an error"""
        path = self.make_zip({})

        with self.assertRaisesMessage(Exception, 'No files found in the ZIP archive'):
            extract_first_file(path, self.folder)


class ParseUsdaLineTestCase(SimpleTestCase):
    """
    Tests decoding the lines of a USDA dataset
    """

    def test_product_lines(self):
        """A product line is decoded with or without the trailing comma"""
        self.assertEqual(parse_usda_line('  {"fdcId": 1},\n'), {'fdcId': 1})
        self.assertEqual(parse_usda_line('{"fdcId": 2}\n'), {'fdcId': 2})

    def test_wrapping_lines_are_skipped(self):
        """The opening line of the list and the closing brace give None"""
        for line in ('{"BrandedFoods": [\n', '{"FoundationFoods": [\n', '}\n'):
            with self.subTest(line=line):
                self.assertIsNone(parse_usda_line(line))

    def test_broken_line(self):
        """A line that is not JSON raises"""
        with self.assertRaises(JSONDecodeError):
            parse_usda_line('{"fdcId": \n')


class ScanOffDumpCodesTestCase(TempFolderMixin, SimpleTestCase):
    """
    Tests collecting the product codes from the Open Food Facts dump
    """

    def test_codes_and_parse_errors(self):
        """Codes are collected as strings, broken lines are counted"""
        path = os.path.join(self.folder, 'dump.jsonl.gz')
        with gzip.open(path, 'wt') as dump:
            for line in ({'code': '0123'}, {'code': 456}, {'name': 'no code'}, {'code': '0123'}):
                dump.write(json.dumps(line) + '\n')
            dump.write('{broken\n')

        with mock.patch('wger.nutrition.dumps.tqdm', side_effect=lambda it, **kwargs: it):
            codes, parse_errors = scan_off_dump_codes(path)

        self.assertEqual(codes, {'0123', '456'})
        self.assertEqual(parse_errors, 1)


class MissingOffIngredientsTestCase(WgerTestCase):
    """
    Tests finding local Open Food Facts ingredients missing from the dump
    """

    def setUp(self):
        super().setUp()
        Ingredient.objects.update(source_name=Source.WGER.value, remote_id=None)

        self.in_use = MealItem.objects.first().ingredient
        unused = Ingredient.objects.filter(mealitem__isnull=True, logitem__isnull=True)
        self.orphaned, self.present, self.logged = unused[:3]
        LogItem.objects.filter(pk=LogItem.objects.first().pk).update(ingredient=self.logged)
        for code, ingredient in enumerate(
            (self.in_use, self.orphaned, self.present, self.logged), start=1
        ):
            ingredient.source_name = OFF
            ingredient.remote_id = str(code)
            ingredient.save()

    def test_local_off_ingredients(self):
        """Only OFF ingredients with a remote_id count"""
        other = Ingredient.objects.exclude(source_name=OFF).first()
        other.remote_id = '99'
        other.save()
        empty = Ingredient.objects.exclude(source_name=OFF)[1]
        empty.source_name = OFF
        empty.remote_id = ''
        empty.save()

        self.assertEqual(
            set(local_off_ingredients()),
            {self.in_use, self.orphaned, self.present, self.logged},
        )

    def test_missing_ingredients_are_split_by_use(self):
        """Used in a meal or the diary counts as in use, the others as orphaned"""
        missing = find_missing_ingredients(local_off_ingredients(), {self.present.remote_id})

        self.assertEqual(missing, MissingIngredients(total=3, orphaned=1, in_use=2))

    def test_nothing_missing(self):
        """When every code is in the dump nothing is missing"""
        codes = {'1', '2', '3', '4', 'not local'}

        missing = find_missing_ingredients(local_off_ingredients(), codes)

        self.assertEqual(missing, MissingIngredients(total=0, orphaned=0, in_use=0))
