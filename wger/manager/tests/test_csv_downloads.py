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
import csv
import io

# Django
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

# Third Party
from rest_framework import status

# wger
from wger.core.models import Language
from wger.core.tests.api_base_test import ApiBaseTestCase
from wger.core.tests.base_testcase import BaseTestCase
from wger.exercises.models import (
    Equipment,
    Exercise,
    Translation,
)
from wger.manager.csv_import import (
    CSV_COLUMNS,
    parse_routine_csv,
)


URL_NAMES = ('routine-import-template', 'routine-import-exercises')


class CsvDownloadTestCase(BaseTestCase, ApiBaseTestCase):
    """
    Base class with helpers for the downloads
    """

    def download(self, url_name: str, language: str = 'en'):
        return self.client.get(reverse(url_name), headers={'accept-language': language})

    def get_rows(self, language: str = 'en', delimiter: str = ',') -> list[list[str]]:
        """The rows of the exercise list"""
        response = self.download('routine-import-exercises', language)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        content = response.content.decode('utf-8-sig')
        return list(csv.reader(io.StringIO(content, newline=''), delimiter=delimiter))


class CsvDownloadsTestCase(CsvDownloadTestCase):
    """
    Tests what both downloads have in common
    """

    def test_anonymous(self):
        """Anonymous users can't download the files, the error is JSON"""
        for url_name in URL_NAMES:
            for accept in ('*/*', 'text/csv'):
                with self.subTest(url_name=url_name, accept=accept):
                    response = self.client.get(reverse(url_name), headers={'accept': accept})
                    self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
                    self.assertIn('detail', response.json() if accept == '*/*' else response.data)

    def test_response(self):
        """The files are downloads that Excel opens as UTF-8"""
        self.authenticate('test')
        for url_name in URL_NAMES:
            for accept in ('*/*', 'text/csv', 'application/json'):
                with self.subTest(url_name=url_name, accept=accept):
                    response = self.client.get(reverse(url_name), headers={'accept': accept})
                    self.assertEqual(response.status_code, status.HTTP_200_OK)
                    self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
                    self.assertRegex(
                        response['Content-Disposition'], r'^attachment; filename=wger-[a-z-]+\.csv$'
                    )
                    self.assertEqual(int(response['Content-Length']), len(response.content))
                    self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))

    def test_delimiter(self):
        """Languages with a decimal comma get semicolons, as Excel expects them"""
        self.authenticate('test')
        for url_name in URL_NAMES:
            for language, delimiter in (('en', b','), ('de', b';')):
                with self.subTest(url_name=url_name, language=language):
                    header = self.download(url_name, language).content.splitlines()[0]
                    self.assertIn(b'exercise' + delimiter, header)


class CsvTemplateTestCase(CsvDownloadTestCase):
    """
    Tests the download of the template
    """

    def test_template_can_be_imported(self):
        """The parser accepts the template in every format, with all kinds of days"""
        self.authenticate('test')
        for language in ('en', 'de'):
            with self.subTest(language):
                days = parse_routine_csv(self.download('routine-import-template', language).content)
                self.assertEqual(
                    [(day.name, day.is_rest, [len(slot) for slot in day.slots]) for day in days],
                    [('Push', False, [1, 2]), ('Rest', True, []), ('Pull', False, [1])],
                )

    def test_template_has_all_columns(self):
        """Every column is there and has an example"""
        self.authenticate('test')
        content = self.download('routine-import-template').content.decode('utf-8-sig')
        rows = list(csv.DictReader(io.StringIO(content, newline='')))
        self.assertEqual(tuple(rows[0]), CSV_COLUMNS)
        for column in CSV_COLUMNS:
            self.assertTrue(any(row[column] for row in rows), column)


class CsvExerciseListTestCase(CsvDownloadTestCase):
    """
    Tests the download of the exercise names
    """

    def setUp(self):
        super().setUp()
        self.authenticate('test')
        self.exercise = Exercise.objects.get(translations__name='An exercise')

    def test_content(self):
        """All exercises are listed by name, with their category and equipment"""
        equipment = [Equipment.objects.create(name=name) for name in ('First thing', 'Other thing')]
        self.exercise.equipment.set(equipment)

        header, *rows = self.get_rows()
        self.assertEqual(header, ['exercise', 'category', 'equipment'])
        self.assertEqual(len(rows), Exercise.with_translations.count())
        self.assertEqual(rows, sorted(rows, key=lambda row: row[0].casefold()))
        self.assertIn(
            ['An exercise', self.exercise.category.name, 'First thing, Other thing'], rows
        )

    def test_language(self):
        """The names are in the user's language, with English as fallback"""
        Translation.objects.update_or_create(
            exercise=self.exercise,
            language=Language.objects.get(short_name='de'),
            defaults={'name': 'Eine Übung', 'description_source': 'a' * 40},
        )
        names = [row[0] for row in self.get_rows('de', ';')]
        self.assertIn('Eine Übung', names)
        self.assertNotIn('An exercise', names)
        self.assertIn('Very cool exercise', names)

    def test_formulas(self):
        """Names contributed by users can't be run as a formula"""
        self.exercise.translations.filter(name='An exercise').update(name='=HYPERLINK("x")')
        self.assertIn('\'=HYPERLINK("x")', [row[0] for row in self.get_rows()])

    def test_names_match_in_the_preview(self):
        """A name copied from the list is found, unless several exercises have it"""
        names = [row[0] for row in self.get_rows()[1:]]
        lines = ['day,exercise,sets,reps', *(f'A,{name},3,8' for name in names)]
        response = self.client.post(
            reverse('routine-import-preview'),
            {'file': io.BytesIO('\n'.join(lines).encode())},
            format='multipart',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['name'] for item in response.json()['unmatched']],
            [name for name in dict.fromkeys(names) if names.count(name) > 1],
        )

    def test_number_of_queries(self):
        """More exercises don't need more queries"""

        def count_queries() -> int:
            with CaptureQueriesContext(connection) as queries:
                self.get_rows()
            return len(queries)

        count_queries()
        before = count_queries()
        for i in range(10):
            exercise = Exercise.objects.create(category=self.exercise.category)
            Translation.objects.create(
                exercise=exercise,
                language=Language.objects.get(short_name='en'),
                name=f'New {i}',
                description_source='a' * 40,
            )
        self.assertEqual(count_queries(), before)
