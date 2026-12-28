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

# Django
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

# Third Party
from rest_framework import status

# wger
from wger.core.models import Language
from wger.core.tests.api_base_test import ApiBaseTestCase
from wger.core.tests.base_testcase import (
    BaseTestCase,
    WgerTestCase,
    requires_postgres,
)
from wger.exercises.models import (
    Alias,
    Exercise,
    Translation,
)
from wger.manager.consts import (
    MAX_IMPORT_FILE_SIZE,
    WEIGHT_UNIT_KG,
    WEIGHT_UNIT_LB,
)
from wger.manager.csv_preview import (
    MAX_SUGGESTIONS,
    match_exercises,
)
from wger.manager.models import (
    Routine,
    SlotEntry,
)


class MatchExercisesTestCase(WgerTestCase):
    """
    Tests finding exercises by their name
    """

    def setUp(self):
        super().setUp()
        self.exercise = self.get_exercise('An exercise')
        self.other_exercise = self.get_exercise('Very cool exercise')

    @staticmethod
    def get_exercise(name: str) -> Exercise:
        return Exercise.objects.get(translations__name=name)

    @staticmethod
    def add_translation(exercise: Exercise, language: str, name: str):
        Translation.objects.update_or_create(
            exercise=exercise,
            language=Language.objects.get(short_name=language),
            defaults={'name': name, 'description_source': 'a' * 40},
        )

    def match(self, name: str):
        return next(iter(match_exercises([name]).values()))

    def test_exact_name(self):
        """The case and additional spaces are ignored, the result has the real name"""
        for name in ('An exercise', 'AN EXERCISE', ' an   exercise '):
            with self.subTest(name):
                match = self.match(name)
                self.assertEqual(match.exercise, self.exercise.pk)
                self.assertEqual(match.name, 'An exercise')

    def test_case_of_umlauts(self):
        """The case is also ignored for characters outside of ASCII"""
        self.add_translation(self.exercise, 'de', 'Übung')
        self.assertEqual(self.match('üBUNG').exercise, self.exercise.pk)

    def test_alias(self):
        """An alias matches if no exercise has the name"""
        self.assertEqual(self.match('A different name').exercise, self.exercise.pk)

        Alias.objects.create(
            translation=self.exercise.translations.first(), alias='Very cool exercise'
        )
        self.assertEqual(self.match('Very cool exercise').exercise, self.other_exercise.pk)

    def test_languages(self):
        """The user's language and English win over other languages"""
        self.add_translation(self.exercise, 'de', 'Push Press')
        self.assertEqual(self.match('Push Press').exercise, self.exercise.pk)

        self.add_translation(self.other_exercise, 'en', 'Push Press')
        self.assertEqual(self.match('Push Press').exercise, self.other_exercise.pk)

        with translation.override('de'):
            match = self.match('Push Press')
        self.assertIsNone(match.exercise)
        self.assertEqual(
            {suggestion['id'] for suggestion in match.suggestions},
            {self.exercise.pk, self.other_exercise.pk},
        )

    def test_name_in_users_language(self):
        """A match is shown in the user's language, with English as fallback"""
        self.add_translation(self.exercise, 'de', 'Eine Übung')
        with translation.override('de'):
            self.assertEqual(self.match('An exercise').name, 'Eine Übung')
            self.assertEqual(self.match('Very cool exercise').name, 'Very cool exercise')

    def test_ambiguous_name(self):
        """If several exercises have the name, the user chooses between them"""
        match = self.match('Needed for demo user')
        expected = Translation.objects.filter(name='Needed for demo user')

        self.assertIsNone(match.exercise)
        self.assertEqual(match.name, 'Needed for demo user')
        self.assertEqual(
            {suggestion['id'] for suggestion in match.suggestions},
            set(expected.values_list('exercise', flat=True)),
        )

    def test_suggestions(self):
        """Without a match the results of the exercise search are suggested"""
        match = self.match('very cool')
        self.assertIsNone(match.exercise)
        self.assertEqual(
            match.suggestions,
            [{'id': self.other_exercise.pk, 'name': 'Very cool exercise'}],
        )
        self.assertEqual(self.match('xyzxyz').suggestions, [])

    @requires_postgres
    def test_suggestions_with_typo(self):
        """The best result of the fuzzy search comes first"""
        self.assertEqual(
            self.match('Verry cool exercize').suggestions[0]['id'], self.other_exercise.pk
        )

    def test_number_of_suggestions(self):
        """Only the first results are suggested"""
        for exercise in Exercise.objects.all():
            self.add_translation(exercise, 'en', f'Common {exercise.pk}')
        self.assertGreater(Exercise.objects.count(), MAX_SUGGESTIONS)
        self.assertEqual(len(self.match('Common').suggestions), MAX_SUGGESTIONS)

    def test_number_of_queries(self):
        """Matched names don't need any additional queries"""
        match_exercises([])
        with CaptureQueriesContext(connection) as queries:
            match_exercises([])
        with self.assertNumQueries(len(queries)):
            match_exercises(['An exercise', 'Very cool exercise', 'Boring exercise'])


class RoutineImportPreviewApiTestCase(BaseTestCase, ApiBaseTestCase):
    """
    Tests the endpoint that reads a routine from a CSV file
    """

    content = (
        'day,exercise,sets,reps,reps_max,weight,weight_unit,rir,rest_seconds,superset,notes\n'
        'Push,an exercise,3,8,12,"62,5",kg,2,120,,Pause\n'
        'Push,Very cool exercise,3,12,,10,,,,A,\n'
        'Push,Unknown thing,3,12,,,,,,A,\n'
        'Rest,,,,,,,,,,\n'
        'Pull,unknown THING,4,6,,,,,,,\n'
    )

    def preview(self, content: str | bytes | None = None):
        content = self.content if content is None else content
        if isinstance(content, str):
            content = content.encode()
        return self.client.post(
            reverse('routine-import-preview'),
            {'file': SimpleUploadedFile('routine.csv', content)},
            format='multipart',
        )

    def test_anonymous(self):
        """Anonymous users can't upload a file"""
        self.assertEqual(self.preview().status_code, status.HTTP_403_FORBIDDEN)

    def test_preview(self):
        """The structure, the values and the matches are returned, nothing is saved"""
        count = Routine.objects.count()
        exercise = Exercise.objects.get(translations__name='An exercise')

        self.authenticate('test')
        response = self.preview()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Routine.objects.count(), count)
        data = response.json()
        self.assertEqual(
            [(day['name'], day['is_rest'], len(day['slots'])) for day in data['days']],
            [('Push', False, 2), ('Rest', True, 0), ('Pull', False, 1)],
        )
        self.assertEqual(len(data['days'][0]['slots'][1]['entries']), 2)
        self.assertEqual(
            data['days'][0]['slots'][0]['entries'][0],
            {
                'exercise': exercise.pk,
                'exercise_name': 'An exercise',
                'comment': 'Pause',
                'repetition_unit': 1,
                'weight_unit': WEIGHT_UNIT_KG,
                'set_nr_configs': [{'iteration': 1, 'value': 3}],
                'repetitions_configs': [{'iteration': 1, 'value': '8.00'}],
                'max_repetitions_configs': [{'iteration': 1, 'value': '12.00'}],
                'weight_configs': [{'iteration': 1, 'value': '62.50'}],
                'rir_configs': [{'iteration': 1, 'value': '2.0'}],
                'rest_configs': [{'iteration': 1, 'value': 120}],
            },
        )

    def test_unmatched(self):
        """An unknown name is listed once and has the same spelling in all its entries"""
        self.authenticate('test')
        data = self.preview().json()

        self.assertEqual(data['unmatched'], [{'name': 'Unknown thing', 'suggestions': []}])
        entries = [
            data['days'][0]['slots'][1]['entries'][1],
            data['days'][2]['slots'][0]['entries'][0],
        ]
        for entry in entries:
            self.assertIsNone(entry['exercise'])
            self.assertEqual(entry['exercise_name'], 'Unknown thing')

    def test_default_weight_unit(self):
        """Exercises without a weight unit get the one of the profile"""
        profile = User.objects.get(username='test').userprofile
        profile.weight_unit = 'lb'
        profile.save()

        self.authenticate('test')
        slots = self.preview().json()['days'][0]['slots']
        self.assertEqual(slots[0]['entries'][0]['weight_unit'], WEIGHT_UNIT_KG)
        self.assertEqual(slots[1]['entries'][0]['weight_unit'], WEIGHT_UNIT_LB)

    def test_preview_can_be_imported(self):
        """The days are accepted by the import endpoint once all exercises are set"""
        self.authenticate('test')
        payload = {'name': 'CSV', 'start': '2026-01-01', 'end': '2026-02-01'}
        payload['days'] = self.preview().json()['days']
        url = reverse('routine-import')
        self.assertEqual(self.client.post(url, payload).status_code, status.HTTP_400_BAD_REQUEST)

        exercise = Exercise.objects.get(translations__name='Boring exercise')
        for day in payload['days']:
            for slot in day['slots']:
                for entry in slot['entries']:
                    entry['exercise'] = entry['exercise'] or exercise.pk
        response = self.client.post(url, payload)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        entries = SlotEntry.objects.filter(slot__day__routine=response.json()['id'])
        self.assertEqual(entries.count(), 4)
        self.assertEqual(entries.filter(exercise=exercise).count(), 2)

    def test_errors(self):
        """Errors have their position, errors of the whole file don't"""
        self.authenticate('test')
        response = self.preview('day,exercise,sets,reps\nPush,An exercise,x,8\n')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json(),
            {
                'errors': [
                    {
                        'row': 1,
                        'line_start': 2,
                        'line_end': 2,
                        'column': 'sets',
                        'message': 'Enter a whole number.',
                    }
                ]
            },
        )

        cases = {
            'empty': ('', 'empty'),
            # Would be valid if it was cut off at the limit
            'too large': (self.content + '\n' * MAX_IMPORT_FILE_SIZE, 'larger than'),
        }
        for name, (content, message) in cases.items():
            with self.subTest(name):
                response = self.preview(content)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                errors = response.json()['errors']
                self.assertEqual([error['row'] for error in errors], [None])
                self.assertIn(message, errors[0]['message'])

    def test_no_file(self):
        """A request without a file is rejected"""
        self.authenticate('test')
        response = self.client.post(reverse('routine-import-preview'), {}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('file', response.json())
