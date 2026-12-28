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
import copy
import datetime
from decimal import Decimal
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

# Third Party
from rest_framework import status

# wger
from wger.core.tests.api_base_test import ApiBaseTestCase
from wger.core.tests.base_testcase import BaseTestCase
from wger.exercises.models import Exercise
from wger.manager.consts import (
    MAX_IMPORT_ENTRIES,
    WEIGHT_UNIT_LB,
)
from wger.manager.models import (
    Day,
    RestConfig,
    Routine,
    SlotEntry,
)


class RoutineImportApiTestCase(BaseTestCase, ApiBaseTestCase):
    """
    Tests the endpoint that creates a complete routine in one request
    """

    def setUp(self):
        super().setUp()
        self.exercises = list(Exercise.objects.order_by('pk')[:3])
        self.payload = {
            'name': 'Imported routine',
            'description': 'From a file',
            'start': '2026-01-01',
            'end': '2026-02-01',
            'fit_in_week': True,
            'days': [
                {
                    'name': 'Push',
                    'slots': [
                        {
                            'entries': [
                                {
                                    'exercise': self.exercises[0].pk,
                                    'comment': 'Pause at chest',
                                    'weight_unit': WEIGHT_UNIT_LB,
                                    'set_nr_configs': [{'iteration': 1, 'value': 3}],
                                    'repetitions_configs': [{'iteration': 1, 'value': 8}],
                                    'max_repetitions_configs': [{'iteration': 1, 'value': 12}],
                                    'weight_configs': [{'iteration': 1, 'value': '62.50'}],
                                    'rir_configs': [{'iteration': 1, 'value': '1.5'}],
                                    'rest_configs': [{'iteration': 1, 'value': 120}],
                                }
                            ]
                        },
                        {'entries': [self.entry(1), self.entry(2)]},
                    ],
                },
                {'name': 'Rest', 'is_rest': True},
                {'name': 'Push', 'slots': [{'entries': [self.entry(0)]}]},
            ],
        }

    def entry(self, index: int) -> dict:
        """A slot entry with only the required values"""
        return {
            'exercise': self.exercises[index].pk,
            'set_nr_configs': [{'value': 4}],
        }

    def import_routine(self, payload: dict | None = None):
        return self.client.post(reverse('routine-import'), payload or self.payload)

    def assert_rejected(self, payload: dict) -> dict:
        """The payload is answered with a 400 and nothing is created"""
        count = Routine.objects.count()
        response = self.import_routine(payload)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Routine.objects.count(), count)
        return response.json()

    def test_anonymous(self):
        """Anonymous users can't import"""
        count = Routine.objects.count()
        response = self.import_routine()

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Routine.objects.count(), count)

    def test_import(self):
        """The complete structure is created in the order of the payload"""
        self.authenticate('test')
        response = self.import_routine()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        routine = Routine.objects.get(pk=response.json()['id'])
        self.assertEqual(routine.user.username, 'test')
        self.assertEqual(routine.name, 'Imported routine')
        self.assertEqual(routine.start, datetime.date(2026, 1, 1))
        self.assertEqual(routine.end, datetime.date(2026, 2, 1))
        self.assertTrue(routine.fit_in_week)

        self.assertEqual(
            list(routine.days.values_list('order', 'name', 'is_rest')),
            [(1, 'Push', False), (2, 'Rest', True), (3, 'Push', False)],
        )
        slots = list(routine.days.first().slots.all())
        self.assertEqual([slot.order for slot in slots], [1, 2])
        self.assertEqual([slot.is_superset for slot in slots], [False, True])
        self.assertEqual(
            list(slots[1].entries.values_list('order', 'exercise')),
            [(1, self.exercises[1].pk), (2, self.exercises[2].pk)],
        )

    def test_import_values(self):
        """The starting values end up in the set data of the first iteration"""
        self.authenticate('test')
        response = self.import_routine()

        entry = SlotEntry.objects.filter(
            slot__day__routine=response.json()['id'], comment='Pause at chest'
        ).get()
        data = entry.get_config_data(1)
        self.assertEqual(data.exercise, self.exercises[0].pk)
        self.assertEqual(data.sets, 3)
        self.assertEqual(data.repetitions, 8)
        self.assertEqual(data.max_repetitions, 12)
        self.assertEqual(data.weight, Decimal('62.5'))
        self.assertEqual(data.weight_unit, WEIGHT_UNIT_LB)
        self.assertEqual(data.rir, Decimal('1.5'))
        self.assertEqual(data.rest, 120)

    def test_same_result_as_single_requests(self):
        """Imported objects have the values they would get from being saved one by one"""
        profile = User.objects.get(username='test').userprofile
        profile.weight_rounding = Decimal('2.5')
        profile.repetitions_rounding = Decimal('1')
        profile.save()

        self.authenticate('test')
        routine = Routine.objects.get(pk=self.import_routine().json()['id'])
        entry = SlotEntry.objects.filter(slot__day__routine=routine).first()
        config = entry.setsconfig_set.get()

        saved_entry = SlotEntry(slot=entry.slot, exercise=entry.exercise)
        saved_entry.save()
        saved_config = saved_entry.setsconfig_set.create(iteration=1, value=3)

        self.assertEqual(entry.weight_rounding, Decimal('2.5'))
        self.assertEqual(entry.weight_rounding, saved_entry.weight_rounding)
        self.assertEqual(entry.repetition_rounding, saved_entry.repetition_rounding)
        self.assertEqual(config.operation, saved_config.operation)
        self.assertEqual(config.step, saved_config.step)

    def test_always_private(self):
        """The template flags are ignored"""
        self.authenticate('test')
        response = self.import_routine({**self.payload, 'is_template': True, 'is_public': True})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        routine = Routine.objects.get(pk=response.json()['id'])
        self.assertFalse(routine.is_template)
        self.assertFalse(routine.is_public)

    def test_accepts_structure_response(self):
        """The output of the structure endpoint can be imported again"""
        self.authenticate('test')
        pk = self.import_routine().json()['id']
        structure = self.client.get(reverse('routine-structure', kwargs={'pk': pk})).json()
        response = self.import_routine(structure)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(response.json()['id'], pk)

    def test_failure_creates_nothing(self):
        """An error in the last step also rolls back the routine and its days"""
        self.authenticate('test')
        nr_routines = Routine.objects.count()
        nr_days = Day.objects.count()

        with (
            mock.patch.object(RestConfig.objects, 'bulk_create', side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.import_routine()

        self.assertEqual(Routine.objects.count(), nr_routines)
        self.assertEqual(Day.objects.count(), nr_days)

    def test_number_of_queries(self):
        """Each additional exercise costs one query, the lookup of the exercise"""
        self.authenticate('test')

        def count_queries(nr_days: int) -> int:
            day = {'name': 'A', 'slots': [{'entries': [self.entry(0)]}]}
            with CaptureQueriesContext(connection) as queries:
                response = self.import_routine({**self.payload, 'days': [day] * nr_days})
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            return len(queries)

        # Fills the caches of the user, so that both requests start equal
        count_queries(1)
        self.assertEqual(count_queries(21) - count_queries(1), 20)

    def test_invalid_entries(self):
        """Invalid values, progression rules and unsupported configs are rejected"""
        self.authenticate('test')
        cases = {
            'unresolved exercise': {'exercise': None},
            'unknown exercise': {'exercise': 0},
            'no sets': {'set_nr_configs': []},
            'too many sets': {'set_nr_configs': [{'value': 51}]},
            'invalid rir': {'rir_configs': [{'value': '1.3'}]},
            'weight too high': {'weight_configs': [{'value': 3001}]},
            'comment too long': {'comment': 'a' * 101},
            'later iteration': {'weight_configs': [{'iteration': 2, 'value': 50}]},
            'several configs': {'weight_configs': [{'value': 50}, {'value': 60}]},
            'max weight': {'max_weight_configs': [{'iteration': 1, 'value': 60}]},
        }
        for name, values in cases.items():
            with self.subTest(name):
                payload = copy.deepcopy(self.payload)
                payload['days'][0]['slots'][0]['entries'][0].update(values)
                errors = self.assert_rejected(payload)
                error = errors['days']['0']['slots']['0']['entries']['0']
                self.assertEqual(list(error), list(values))

    def test_invalid_structure(self):
        """A rest day with exercises, an empty slot, no days and wrong dates are rejected"""
        self.authenticate('test')
        slot = {'entries': [self.entry(0)]}
        cases = {
            'no days': {'days': []},
            'rest day with exercises': {'days': [{'is_rest': True, 'slots': [slot]}]},
            'empty slot': {'days': [{'slots': [{'entries': []}]}]},
            'end before start': {'end': '2025-12-31'},
            'end missing': {'end': None},
        }
        for name, values in cases.items():
            with self.subTest(name):
                errors = self.assert_rejected({**self.payload, **values})
                self.assertEqual(list(errors), list(values))

    def test_entry_limit(self):
        """The limit applies to the exercises of all days together"""
        self.authenticate('test')
        half = [{'entries': [self.entry(0)]}] * (MAX_IMPORT_ENTRIES // 2)
        payload = {**self.payload, 'days': [{'slots': half}, {'slots': half}]}
        self.assertEqual(self.import_routine(payload).status_code, status.HTTP_201_CREATED)

        payload['days'].append({'slots': half[:1]})
        self.assertIn('days', self.assert_rejected(payload))
