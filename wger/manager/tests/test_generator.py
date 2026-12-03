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
import datetime
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.core.management import call_command

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.exercises.models import Exercise
from wger.manager.generators import (
    generate_routines,
    generate_workout_diary,
)
from wger.manager.models import (
    Routine,
    Slot,
    WorkoutLog,
    WorkoutSession,
)


class RoutineGeneratorTestCase(WgerTestCase):
    """
    Tests the routine and workout diary generators
    """

    def setUp(self):
        super().setUp()
        Routine.objects.all().delete()
        self.user = User.objects.get(pk=1)

    def test_routines_are_created_for_the_user(self):
        """The routines span six weeks and have 2 to 5 days with 3 to 6 slots each"""
        routines = generate_routines(self.user, 3)

        self.assertEqual(Routine.objects.filter(user=self.user).count(), 3)
        self.assertEqual(Routine.objects.exclude(user=self.user).count(), 0)
        for routine in routines:
            self.assertEqual(routine.end - routine.start, datetime.timedelta(weeks=6))
            days = routine.days.all()
            self.assertTrue(2 <= days.count() <= 5)
            for day in days:
                self.assertTrue(3 <= Slot.objects.filter(day=day).count() <= 6)

    def test_routines_use_the_given_exercises(self):
        """Only exercises from the passed list end up in the slots"""
        exercise = Exercise.objects.first()

        routine = generate_routines(self.user, 1, exercises=[exercise])[0]

        exercise_ids = set(
            Slot.objects.filter(day__routine=routine).values_list('entries__exercise', flat=True)
        )
        self.assertEqual(exercise_ids, {exercise.id})

    def test_diary_logs_every_planned_set(self):
        """Each training day gets one session, every planned set one log"""
        routine = generate_routines(self.user, 1)[0]

        logs = generate_workout_diary(self.user)

        expected = 0
        training_days = set()
        for day_data in routine.date_sequence:
            if day_data.day is None:
                continue
            training_days.add(day_data.date)
            for slot_data in day_data.day.get_slots_gym_mode(day_data.iteration):
                expected += len(slot_data.exercises) * len(slot_data.sets)

        self.assertEqual(len(logs), expected)
        self.assertEqual(WorkoutLog.objects.filter(routine=routine).count(), expected)
        self.assertEqual(
            WorkoutSession.objects.filter(user=self.user, routine=routine).count(),
            len(training_days),
        )

    def test_diary_without_routines_creates_nothing(self):
        """A user without routines gets no logs"""
        self.assertEqual(generate_workout_diary(self.user), [])


class RoutineGeneratorCommandTestCase(WgerTestCase):
    """
    Tests the dummy-generator-routines and dummy-generator-workout-diary commands
    """

    routines_module = import_module('wger.manager.management.commands.dummy-generator-routines')
    diary_module = import_module('wger.manager.management.commands.dummy-generator-workout-diary')

    def test_routines_for_one_user(self):
        """The routine count and all exercises are passed on for the given user"""
        with mock.patch.object(self.routines_module, 'generate_routines') as mock_generate:
            call_command(
                'dummy-generator-routines', '--routines', 3, '--user-id', 1, stdout=StringIO()
            )

        mock_generate.assert_called_once_with(
            User.objects.get(pk=1), 3, list(Exercise.objects.all())
        )

    def test_routines_for_all_users(self):
        """Without a user ID every user gets routines"""
        with mock.patch.object(self.routines_module, 'generate_routines') as mock_generate:
            call_command('dummy-generator-routines', stdout=StringIO())

        users = [c.args[0] for c in mock_generate.call_args_list]
        self.assertEqual(users, list(User.objects.all()))
        self.assertTrue(all(c.args[1] == 10 for c in mock_generate.call_args_list))

    def test_diary_for_one_user(self):
        """The diary is generated for the given user only"""
        with mock.patch.object(self.diary_module, 'generate_workout_diary') as mock_generate:
            call_command('dummy-generator-workout-diary', '--user-id', 1, stdout=StringIO())

        mock_generate.assert_called_once_with(User.objects.get(pk=1))
