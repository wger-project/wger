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

# Django
from django.contrib.auth.models import User
from django.utils import timezone

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.exercises.models.base import Exercise
from wger.exercises.models.category import ExerciseCategory
from wger.manager.consts import (
    REP_UNIT_SECONDS,
    WEIGHT_UNIT_LB,
)
from wger.manager.models.log import WorkoutLog
from wger.manager.models.session import WorkoutSession
from wger.trophies.checkers.date_based import DateBasedChecker
from wger.trophies.checkers.inactivity_return import InactivityReturnChecker
from wger.trophies.checkers.personal_record import PersonalRecordChecker
from wger.trophies.checkers.streak import StreakChecker
from wger.trophies.checkers.time_based import TimeBasedChecker
from wger.trophies.checkers.volume import VolumeChecker
from wger.trophies.checkers.weekend_warrior import WeekendWarriorChecker
from wger.trophies.checkers.workout_count_based import WorkoutCountBasedChecker
from wger.trophies.models import (
    Trophy,
    UserStatistics,
    UserTrophy,
)


class CountBasedCheckerTestCase(WgerTestCase):
    """
    Test the CountBasedChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.trophy = Trophy.objects.create(
            name='Beginner',
            trophy_type=Trophy.TYPE_COUNT,
            checker_class='count_based',
            checker_params={'count': 10},
        )
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_check_not_achieved(self):
        """Test check returns False when count not reached"""
        self.stats.total_workouts = 5
        self.stats.save()

        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertFalse(checker.check())

    def test_check_achieved(self):
        """Test check returns True when count reached"""
        self.stats.total_workouts = 10
        self.stats.save()

        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertTrue(checker.check())

    def test_check_exceeded(self):
        """Test check returns True when count exceeded"""
        self.stats.total_workouts = 15
        self.stats.save()

        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertTrue(checker.check())

    def test_progress_calculation(self):
        """Test progress calculation"""
        self.stats.total_workouts = 5
        self.stats.save()

        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertEqual(checker.get_progress(), 50.0)

    def test_progress_capped_at_100(self):
        """Test progress is capped at 100%"""
        self.stats.total_workouts = 15
        self.stats.save()

        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertEqual(checker.get_progress(), 100.0)

    def test_get_current_value(self):
        """Test getting current workout count"""
        self.stats.total_workouts = 7
        self.stats.save()

        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertEqual(checker.get_current_value(), 7)

    def test_get_target_value(self):
        """Test getting target workout count"""
        checker = WorkoutCountBasedChecker(self.user, self.trophy, {'count': 10})
        self.assertEqual(checker.get_target_value(), 10)


class StreakCheckerTestCase(WgerTestCase):
    """
    Test the StreakChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.trophy = Trophy.objects.create(
            name='Unstoppable',
            trophy_type=Trophy.TYPE_SEQUENCE,
            checker_class='streak',
            checker_params={'days': 30},
        )
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_check_not_achieved(self):
        """Test check returns False when streak not reached"""
        self.stats.current_streak = 15
        self.stats.save()

        checker = StreakChecker(self.user, self.trophy, {'days': 30})
        self.assertFalse(checker.check())

    def test_check_achieved(self):
        """Test check returns True when streak reached"""
        self.stats.current_streak = 30
        self.stats.save()

        checker = StreakChecker(self.user, self.trophy, {'days': 30})
        self.assertTrue(checker.check())

    def test_check_exceeded(self):
        """Test check returns True when streak exceeded"""
        self.stats.current_streak = 45
        self.stats.save()

        checker = StreakChecker(self.user, self.trophy, {'days': 30})
        self.assertTrue(checker.check())

    def test_progress_calculation(self):
        """Test progress calculation"""
        self.stats.current_streak = 15
        self.stats.save()

        checker = StreakChecker(self.user, self.trophy, {'days': 30})
        self.assertEqual(checker.get_progress(), 50.0)

    def test_get_current_value(self):
        """Test getting current streak"""
        self.stats.current_streak = 20
        self.stats.save()

        checker = StreakChecker(self.user, self.trophy, {'days': 30})
        self.assertEqual(checker.get_current_value(), 20)

    def test_get_target_value(self):
        """Test getting target streak"""
        checker = StreakChecker(self.user, self.trophy, {'days': 30})
        self.assertEqual(checker.get_target_value(), 30)


class WeekendWarriorCheckerTestCase(WgerTestCase):
    """
    Test the WeekendWarriorChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.trophy = Trophy.objects.create(
            name='Weekend Warrior',
            trophy_type=Trophy.TYPE_SEQUENCE,
            checker_class='weekend_warrior',
            checker_params={'weekends': 4},
        )
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_check_not_achieved(self):
        """Test check returns False when weekend streak not reached"""
        self.stats.weekend_workout_streak = 2
        self.stats.save()

        checker = WeekendWarriorChecker(self.user, self.trophy, {'weekends': 4})
        self.assertFalse(checker.check())

    def test_check_achieved(self):
        """Test check returns True when weekend streak reached"""
        self.stats.weekend_workout_streak = 4
        self.stats.save()

        checker = WeekendWarriorChecker(self.user, self.trophy, {'weekends': 4})
        self.assertTrue(checker.check())

    def test_check_exceeded(self):
        """Test check returns True when weekend streak exceeded"""
        self.stats.weekend_workout_streak = 6
        self.stats.save()

        checker = WeekendWarriorChecker(self.user, self.trophy, {'weekends': 4})
        self.assertTrue(checker.check())

    def test_progress_calculation(self):
        """Test progress calculation"""
        self.stats.weekend_workout_streak = 2
        self.stats.save()

        checker = WeekendWarriorChecker(self.user, self.trophy, {'weekends': 4})
        self.assertEqual(checker.get_progress(), 50.0)

    def test_get_current_value(self):
        """Test getting current weekend streak"""
        self.stats.weekend_workout_streak = 3
        self.stats.save()

        checker = WeekendWarriorChecker(self.user, self.trophy, {'weekends': 4})
        self.assertEqual(checker.get_current_value(), 3)

    def test_get_target_value(self):
        """Test getting target weekend streak"""
        checker = WeekendWarriorChecker(self.user, self.trophy, {'weekends': 4})
        self.assertEqual(checker.get_target_value(), 4)


class VolumeCheckerTestCase(WgerTestCase):
    """
    Test the VolumeChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.trophy = Trophy.objects.create(
            name='Lifter',
            trophy_type=Trophy.TYPE_VOLUME,
            checker_class='volume',
            checker_params={'kg': 5000},
        )
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_check_not_achieved(self):
        """Test check returns False when volume not reached"""
        self.stats.total_weight_lifted = Decimal('2500.00')
        self.stats.save()

        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        self.assertFalse(checker.check())

    def test_check_achieved(self):
        """Test check returns True when volume reached"""
        self.stats.total_weight_lifted = Decimal('5000.00')
        self.stats.save()

        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        self.assertTrue(checker.check())

    def test_check_exceeded(self):
        """Test check returns True when volume exceeded"""
        self.stats.total_weight_lifted = Decimal('7500.00')
        self.stats.save()

        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        self.assertTrue(checker.check())

    def test_progress_calculation(self):
        """Test progress calculation"""
        self.stats.total_weight_lifted = Decimal('2500.00')
        self.stats.save()

        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        self.assertEqual(checker.get_progress(), 50.0)

    def test_progress_with_decimals(self):
        """Test progress calculation with decimal weights"""
        self.stats.total_weight_lifted = Decimal('1234.56')
        self.stats.save()

        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        progress = checker.get_progress()
        self.assertAlmostEqual(progress, 24.69, places=2)

    def test_get_current_value(self):
        """Test getting current weight lifted"""
        self.stats.total_weight_lifted = Decimal('3000.00')
        self.stats.save()

        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        self.assertEqual(checker.get_current_value(), 3000)

    def test_get_target_value(self):
        """Test getting target weight"""
        checker = VolumeChecker(self.user, self.trophy, {'kg': 5000})
        self.assertEqual(checker.get_target_value(), 5000)


class TimeBasedCheckerTestCase(WgerTestCase):
    """
    Test the TimeBasedChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_early_bird_achieved(self):
        """Test Early Bird trophy (before 6:00 AM)"""
        trophy = Trophy.objects.create(
            name='Early Bird',
            trophy_type=Trophy.TYPE_TIME,
            checker_class='time_based',
            checker_params={'before': '06:00'},
        )

        self.stats.earliest_workout_time = datetime.time(5, 30)
        self.stats.save()

        checker = TimeBasedChecker(self.user, trophy, {'before': '06:00'})
        self.assertTrue(checker.check())

    def test_early_bird_not_achieved(self):
        """Test Early Bird trophy not achieved (after 6:00 AM)"""
        trophy = Trophy.objects.create(
            name='Early Bird',
            trophy_type=Trophy.TYPE_TIME,
            checker_class='time_based',
            checker_params={'before': '06:00'},
        )

        self.stats.earliest_workout_time = datetime.time(7, 0)
        self.stats.save()

        checker = TimeBasedChecker(self.user, trophy, {'before': '06:00'})
        self.assertFalse(checker.check())

    def test_night_owl_achieved(self):
        """Test Night Owl trophy (after 9:00 PM)"""
        trophy = Trophy.objects.create(
            name='Night Owl',
            trophy_type=Trophy.TYPE_TIME,
            checker_class='time_based',
            checker_params={'after': '21:00'},
        )

        self.stats.latest_workout_time = datetime.time(22, 30)
        self.stats.save()

        checker = TimeBasedChecker(self.user, trophy, {'after': '21:00'})
        self.assertTrue(checker.check())

    def test_night_owl_not_achieved(self):
        """Test Night Owl trophy not achieved (before 9:00 PM)"""
        trophy = Trophy.objects.create(
            name='Night Owl',
            trophy_type=Trophy.TYPE_TIME,
            checker_class='time_based',
            checker_params={'after': '21:00'},
        )

        self.stats.latest_workout_time = datetime.time(20, 0)
        self.stats.save()

        checker = TimeBasedChecker(self.user, trophy, {'after': '21:00'})
        self.assertFalse(checker.check())

    def test_no_workout_time_recorded(self):
        """Test when no workout time is recorded"""
        trophy = Trophy.objects.create(
            name='Early Bird',
            trophy_type=Trophy.TYPE_TIME,
            checker_class='time_based',
            checker_params={'before': '06:00'},
        )

        checker = TimeBasedChecker(self.user, trophy, {'before': '06:00'})
        self.assertFalse(checker.check())

    def test_workout_at_the_limit_does_not_count(self):
        """A workout exactly at the 'before' or 'after' time does not earn the trophy"""
        self.stats.earliest_workout_time = datetime.time(6, 0)
        self.stats.latest_workout_time = datetime.time(21, 0)
        self.stats.save()

        trophy = Trophy.objects.create(name='Time', trophy_type=Trophy.TYPE_TIME)
        self.assertFalse(TimeBasedChecker(self.user, trophy, {'before': '06:00'}).check())
        self.assertFalse(TimeBasedChecker(self.user, trophy, {'after': '21:00'}).check())

    def test_invalid_params_never_achieve(self):
        """Missing or malformed times make the check fail instead of raising"""
        self.stats.earliest_workout_time = datetime.time(0, 1)
        self.stats.latest_workout_time = datetime.time(23, 59)
        self.stats.save()

        trophy = Trophy.objects.create(name='Time', trophy_type=Trophy.TYPE_TIME)
        for params in (
            {},
            {'before': 'early'},
            {'before': '25:00'},
            {'after': None, 'before': None},
            {'after': 2100},
            {'before': '06:00', 'after': 'late'},
        ):
            with self.subTest(params=params):
                checker = TimeBasedChecker(self.user, trophy, params)
                self.assertFalse(checker.validate_params())
                self.assertFalse(checker.check())
                self.assertEqual(checker.get_progress(), 0.0)

    def test_progress_is_binary(self):
        """Progress is 100 once achieved and 0 before"""
        trophy = Trophy.objects.create(name='Time', trophy_type=Trophy.TYPE_TIME)
        checker = TimeBasedChecker(self.user, trophy, {'before': '06:00'})
        self.assertEqual(checker.get_progress(), 0.0)

        self.stats.earliest_workout_time = datetime.time(5, 59)
        self.stats.save()
        checker = TimeBasedChecker(self.user, trophy, {'before': '06:00'})
        self.assertEqual(checker.get_progress(), 100.0)


class DateBasedCheckerTestCase(WgerTestCase):
    """
    Test the DateBasedChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.trophy = Trophy.objects.create(
            name='New Year, New Me',
            trophy_type=Trophy.TYPE_DATE,
            checker_class='date_based',
            checker_params={'month': 1, 'day': 1},
        )
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_check_achieved(self):
        """Test check returns True when worked out on Jan 1st"""
        self.stats.worked_out_jan_1 = True
        self.stats.save()

        checker = DateBasedChecker(self.user, self.trophy, {'month': 1, 'day': 1})
        self.assertTrue(checker.check())

    def test_check_not_achieved(self):
        """Test check returns False when not worked out on Jan 1st"""
        self.stats.worked_out_jan_1 = False
        self.stats.save()

        checker = DateBasedChecker(self.user, self.trophy, {'month': 1, 'day': 1})
        self.assertFalse(checker.check())

    def test_get_progress(self):
        """Test progress is either 0 or 100 for date-based trophies"""
        self.stats.worked_out_jan_1 = False
        self.stats.save()

        checker = DateBasedChecker(self.user, self.trophy, {'month': 1, 'day': 1})
        self.assertEqual(checker.get_progress(), 0.0)

        self.stats.worked_out_jan_1 = True
        self.stats.save()

        checker = DateBasedChecker(self.user, self.trophy, {'month': 1, 'day': 1})
        self.assertEqual(checker.get_progress(), 100.0)

    def test_check_other_date_achieved(self):
        """Dates other than Jan 1st are looked up in the sessions"""

        WorkoutSession.objects.create(
            user=self.user,
            datetime_start=timezone.make_aware(datetime.datetime(2024, 12, 24, 12, 0)),
        )

        checker = DateBasedChecker(self.user, self.trophy, {'month': 12, 'day': 24})
        self.assertTrue(checker.check())

    def test_check_other_date_not_achieved(self):
        """No session on that day means the trophy is not achieved"""

        WorkoutSession.objects.create(
            user=self.user,
            datetime_start=timezone.make_aware(datetime.datetime(2024, 12, 23, 12, 0)),
        )

        checker = DateBasedChecker(self.user, self.trophy, {'month': 12, 'day': 24})
        self.assertFalse(checker.check())

    def test_invalid_params_never_achieve(self):
        """Missing, non-integer or out-of-range month and day make the check fail"""
        self.stats.worked_out_jan_1 = True
        self.stats.save()

        for params in (
            {},
            {'month': 1},
            {'day': 1},
            {'month': '1', 'day': 1},
            {'month': 1, 'day': '1'},
            {'month': 0, 'day': 1},
            {'month': 13, 'day': 1},
            {'month': 1, 'day': 0},
            {'month': 1, 'day': 32},
        ):
            with self.subTest(params=params):
                checker = DateBasedChecker(self.user, self.trophy, params)
                self.assertFalse(checker.validate_params())
                self.assertFalse(checker.check())


class InactivityReturnCheckerTestCase(WgerTestCase):
    """
    Test the InactivityReturnChecker
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.trophy = Trophy.objects.create(
            name='Phoenix',
            trophy_type=Trophy.TYPE_OTHER,
            checker_class='inactivity_return',
            checker_params={'inactive_days': 30},
        )
        self.stats, _ = UserStatistics.objects.get_or_create(user=self.user)

    def test_check_achieved(self):
        """Test check returns True when returned after 30+ days inactive"""
        self.stats.last_inactive_date = datetime.date.today() - datetime.timedelta(days=35)
        self.stats.last_workout_date = datetime.date.today()
        self.stats.save()

        checker = InactivityReturnChecker(self.user, self.trophy, {'inactive_days': 30})
        self.assertTrue(checker.check())

    def test_check_not_achieved_no_inactivity(self):
        """Test check returns False when no inactivity period recorded"""
        self.stats.last_inactive_date = None
        self.stats.save()

        checker = InactivityReturnChecker(self.user, self.trophy, {'inactive_days': 30})
        self.assertFalse(checker.check())

    def test_check_not_achieved_no_return(self):
        """Test check returns False when inactive but no return"""
        self.stats.last_inactive_date = datetime.date.today() - datetime.timedelta(days=35)
        self.stats.last_workout_date = None
        self.stats.save()

        checker = InactivityReturnChecker(self.user, self.trophy, {'inactive_days': 30})
        self.assertFalse(checker.check())

    def test_get_progress(self):
        """Test progress is either 0 or 100 for inactivity return"""
        self.stats.last_inactive_date = None
        self.stats.save()

        checker = InactivityReturnChecker(self.user, self.trophy, {'inactive_days': 30})
        self.assertEqual(checker.get_progress(), 0.0)

        self.stats.last_inactive_date = datetime.date.today() - datetime.timedelta(days=35)
        self.stats.last_workout_date = datetime.date.today()
        self.stats.save()

        checker = InactivityReturnChecker(self.user, self.trophy, {'inactive_days': 30})
        self.assertEqual(checker.get_progress(), 100.0)

    def test_invalid_params_never_achieve(self):
        """A missing, non-integer or non-positive number of days makes the check fail"""
        self.stats.last_inactive_date = datetime.date.today() - datetime.timedelta(days=35)
        self.stats.last_workout_date = datetime.date.today()
        self.stats.save()

        for params in ({}, {'inactive_days': '30'}, {'inactive_days': 0}, {'inactive_days': -5}):
            with self.subTest(params=params):
                checker = InactivityReturnChecker(self.user, self.trophy, params)
                self.assertFalse(checker.validate_params())
                self.assertFalse(checker.check())

    def test_workout_before_inactive_date_is_no_return(self):
        """The last workout has to be after the recorded inactive date"""
        self.stats.last_inactive_date = datetime.date.today() - datetime.timedelta(days=5)
        self.stats.last_workout_date = datetime.date.today() - datetime.timedelta(days=40)
        self.stats.save()

        checker = InactivityReturnChecker(self.user, self.trophy, {'inactive_days': 30})
        self.assertFalse(checker.check())


class PersonalRecordCheckerTestCase(WgerTestCase):
    def setUp(self):
        super().setUp()

        self.user = User.objects.get(username='admin')
        self.exercise = Exercise.objects.create(category=ExerciseCategory.objects.create(name='c3'))

        self.trophy, _ = Trophy.objects.get_or_create(
            name='Personal Record',
            defaults={
                'trophy_type': Trophy.TYPE_OTHER,
                'checker_class': 'personal_record',
                'checker_params': {},
                'is_active': True,
                'is_repeatable': True,
            },
        )

    def test_check_returns_false_with_no_logs(self):
        checker = PersonalRecordChecker(self.user, self.trophy, {})
        self.assertFalse(checker.check())

    def test_first_log_counts_as_pr(self):
        log = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=100)

        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})

        self.assertTrue(checker.check())
        context = checker.get_context_data()
        self.assertIsNotNone(context)

    def award_pr_trophy(self, checker: PersonalRecordChecker):
        """
        Awards the PR trophy, like the signal handler does after a positive check
        """
        UserTrophy.objects.create(
            user=self.user,
            trophy=self.trophy,
            context_data=checker.get_context_data(),
        )

    def test_improvement_detected_and_context_values(self):
        log1 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=100)
        checker1 = PersonalRecordChecker(self.user, self.trophy, {'log': log1})
        self.assertTrue(checker1.check())
        self.award_pr_trophy(checker1)

        log2 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=110)
        checker2 = PersonalRecordChecker(self.user, self.trophy, {'log': log2})
        self.assertTrue(checker2.check())

        context = checker2.get_context_data()
        self.assertIsNotNone(context)

    def test_no_award_if_not_an_improvement(self):
        log1 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=100)
        checker1 = PersonalRecordChecker(self.user, self.trophy, {'log': log1})
        self.assertTrue(checker1.check())
        self.award_pr_trophy(checker1)

        # lower weight
        log2 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=90)
        checker2 = PersonalRecordChecker(self.user, self.trophy, {'log': log2})
        self.assertFalse(checker2.check())

        # same weight
        log3 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=100)
        checker3 = PersonalRecordChecker(self.user, self.trophy, {'log': log3})
        self.assertFalse(checker3.check())

        # better weight but lower repetitions
        log4 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=3, weight=110)
        checker4 = PersonalRecordChecker(self.user, self.trophy, {'log': log4})
        self.assertFalse(checker4.check())

    def test_estimate_1rm(self):
        log = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=100)
        one_rm = round(100 * (36.0 / (37 - 10)), 2)

        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})
        estimate = checker._estimate_one_rep_max()
        self.assertEqual(estimate, one_rm)
        self.assertEqual(checker.get_context_data().get('one_rep_max_estimate'), one_rm)

    def test_estimate_1rm_with_rir(self):
        log = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10, weight=100, rir=2)
        one_rm = round(100 * (36.0 / (37 - 12)), 2)

        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})
        estimate = checker._estimate_one_rep_max()
        self.assertEqual(estimate, one_rm)
        self.assertEqual(checker.get_context_data().get('one_rep_max_estimate'), one_rm)

    def test_estimate_1rm_raises_on_missing_values(self):
        # No log
        checker = PersonalRecordChecker(self.user, self.trophy, {})
        with self.assertRaises(ValueError):
            checker._estimate_one_rep_max()

        # Missing weight
        log = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=10)
        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})
        with self.assertRaises(ValueError):
            checker._estimate_one_rep_max()

        # Missing repetitions
        log = WorkoutLog(user=self.user, exercise=self.exercise, weight=100)
        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})
        with self.assertRaises(ValueError):
            checker._estimate_one_rep_max()

        context = checker.get_context_data()
        self.assertIsNone(context.get('one_rep_max_estimate'))

    def test_estimate_1rm_raises_on_repetitions_37(self):
        log = WorkoutLog(user=self.user, exercise=self.exercise, weight=100, repetitions=37)
        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})
        with self.assertRaises(ValueError):
            checker._estimate_one_rep_max()

    def test_estimate_of_lb_log_is_in_kg(self):
        """The estimate of a set logged in lb is stored in kg"""
        log = WorkoutLog(
            user=self.user,
            exercise=self.exercise,
            repetitions=1,
            weight=225,
            weight_unit_id=WEIGHT_UNIT_LB,
        )
        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})

        self.assertEqual(checker._estimate_one_rep_max(), 102.06)

    def test_lb_log_compared_in_kg(self):
        """A set in lb beats a kg record only if it is heavier after conversion"""
        log1 = WorkoutLog(user=self.user, exercise=self.exercise, repetitions=1, weight=100)
        checker1 = PersonalRecordChecker(self.user, self.trophy, {'log': log1})
        self.assertTrue(checker1.check())
        self.award_pr_trophy(checker1)

        # 200 lb = 90.72 kg
        log2 = WorkoutLog(
            user=self.user,
            exercise=self.exercise,
            repetitions=1,
            weight=200,
            weight_unit_id=WEIGHT_UNIT_LB,
        )
        self.assertFalse(PersonalRecordChecker(self.user, self.trophy, {'log': log2}).check())

        # 225 lb = 102.06 kg
        log3 = WorkoutLog(
            user=self.user,
            exercise=self.exercise,
            repetitions=1,
            weight=225,
            weight_unit_id=WEIGHT_UNIT_LB,
        )
        self.assertTrue(PersonalRecordChecker(self.user, self.trophy, {'log': log3}).check())

    def test_log_in_seconds_is_no_pr(self):
        """A set not counted in repetitions is never a personal record"""
        log = WorkoutLog(
            user=self.user,
            exercise=self.exercise,
            repetitions=30,
            repetitions_unit_id=REP_UNIT_SECONDS,
            weight=20,
        )
        checker = PersonalRecordChecker(self.user, self.trophy, {'log': log})

        self.assertFalse(checker.check())
