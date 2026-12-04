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
from decimal import Decimal
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone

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
    SlotEntry,
    WorkoutLog,
    WorkoutSession,
)
from wger.trophies.models import UserStatistics
from wger.utils.cache import CacheKeyMapper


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

    def test_routines_follow_each_other(self):
        """The first routine runs today, each further one ends the day before the previous starts"""
        routines = generate_routines(self.user, 3)

        self.assertTrue(routines[0].start <= datetime.date.today() < routines[0].end)
        for newer, older in zip(routines, routines[1:]):
            self.assertEqual(older.end, newer.start - datetime.timedelta(days=1))

    def test_slot_entries_use_the_users_repetition_rounding(self):
        """The repetition rounding comes from the profile, the weight rounding is 2.5"""
        self.user.userprofile.repetitions_rounding = 2
        self.user.userprofile.save()

        routine = generate_routines(self.user, 1)[0]

        entries = SlotEntry.objects.filter(slot__day__routine=routine)
        self.assertTrue(entries.exists())
        self.assertEqual(
            set(entries.values_list('repetition_rounding', 'weight_rounding')),
            {(Decimal(2), Decimal('2.5'))},
        )

    def test_routines_use_the_given_exercises(self):
        """Only exercises from the passed list end up in the slots"""
        exercise = Exercise.objects.first()

        routine = generate_routines(self.user, 1, exercises=[exercise])[0]

        exercise_ids = set(
            Slot.objects.filter(day__routine=routine).values_list('entries__exercise', flat=True)
        )
        self.assertEqual(exercise_ids, {exercise.id})

    def routine_until_after_today(self) -> Routine:
        """A generated routine that started ten days ago, so it also has days to come"""
        routine = generate_routines(self.user, 1)[0]
        routine.start = timezone.localdate(timezone=self.user.userprofile.zone_info) - (
            datetime.timedelta(days=10)
        )
        routine.end = routine.start + datetime.timedelta(weeks=6)
        routine.save()
        return routine

    def test_diary_logs_every_planned_set_up_to_today(self):
        """Each past training day gets one session, every planned set one log, no future day"""
        routine = self.routine_until_after_today()
        today = timezone.localdate(timezone=self.user.userprofile.zone_info)
        expected = 0
        training_days = set()
        future_days = set()
        for day_data in routine.date_sequence:
            if day_data.day is None:
                continue
            if day_data.date > today:
                future_days.add(day_data.date)
                continue
            training_days.add(day_data.date)
            for slot_data in day_data.day.get_slots_gym_mode(day_data.iteration):
                expected += len(slot_data.exercises) * len(slot_data.sets)

        logs = generate_workout_diary(self.user)

        self.assertTrue(future_days)
        self.assertEqual(len(logs), expected)
        self.assertEqual(WorkoutLog.objects.filter(routine=routine).count(), expected)
        sessions = WorkoutSession.objects.filter(user=self.user, routine=routine)
        self.assertEqual(
            {timezone.localtime(s.datetime_start).date() for s in sessions}, training_days
        )
        self.assertEqual(sessions.count(), len(training_days))

    def test_diary_only_logs_the_last_weeks(self):
        """With weeks, the logged days start that many weeks ago and older routines stay empty"""
        routines = generate_routines(self.user, 3)
        today = timezone.localdate(timezone=self.user.userprofile.zone_info)
        first_day = today - datetime.timedelta(weeks=2)

        logs = generate_workout_diary(self.user, weeks=2)

        self.assertTrue(logs)
        dates = {timezone.localtime(log.date).date() for log in logs}
        self.assertGreaterEqual(min(dates), first_day)
        self.assertLessEqual(max(dates), today)
        self.assertFalse(WorkoutLog.objects.filter(routine=routines[2]).exists())

    def test_diary_resets_the_date_sequence_cache(self):
        """The date sequence cached before the logs existed is dropped"""
        routine = generate_routines(self.user, 1)[0]

        generate_workout_diary(self.user)

        self.assertIsNone(cache.get(CacheKeyMapper.routine_date_sequence_key(routine.id)))

    def test_diary_updates_statistics_and_activity_once(self):
        """Statistics, last activity and one trophy evaluation follow the new logs"""
        self.routine_until_after_today()

        with mock.patch('wger.manager.generators._trigger_trophy_evaluation') as mock_trophies:
            generate_workout_diary(self.user)

        sessions = WorkoutSession.objects.filter(user=self.user)
        stats = UserStatistics.objects.get(user=self.user)
        self.assertEqual(stats.total_workouts, sessions.count())
        self.assertGreater(stats.total_weight_lifted, 0)
        self.user.usercache.refresh_from_db()
        self.assertEqual(
            self.user.usercache.last_activity,
            max(timezone.localtime(s.datetime_start).date() for s in sessions),
        )
        mock_trophies.assert_called_once_with(self.user.id)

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
