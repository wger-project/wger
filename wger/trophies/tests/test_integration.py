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
from unittest import mock

# Django
from django.conf import settings
from django.contrib.auth.models import User

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.exercises.models.base import Exercise
from wger.exercises.models.category import ExerciseCategory
from wger.manager.models import (
    WorkoutLog,
    WorkoutSession,
)
from wger.trophies.models import (
    Trophy,
    UserStatistics,
    UserTrophy,
)
from wger.trophies.services.statistics import UserStatisticsService
from wger.trophies.services.trophy import TrophyService
from wger.trophies.signals import (
    workout_log_saved,
    workout_session_saved,
)


class TrophyIntegrationTestCase(WgerTestCase):
    """
    Integration tests for end-to-end trophy workflows
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')

        # Set recent login to avoid being skipped by should_skip_user
        # Django
        from django.utils import timezone

        self.user.last_login = timezone.now()
        self.user.save()

        # Delete workout data, migration trophies, and existing data to ensure clean state
        WorkoutLog.objects.filter(user=self.user).delete()
        WorkoutSession.objects.filter(user=self.user).delete()
        Trophy.objects.all().delete()
        UserTrophy.objects.all().delete()
        UserStatistics.objects.all().delete()

        # Create the standard trophies
        self.beginner_trophy = Trophy.objects.create(
            name='Beginner',
            trophy_type=Trophy.TYPE_COUNT,
            checker_class='workout_count_based',
            checker_params={'count': 1},
            is_active=True,
        )

        self.lifter_trophy = Trophy.objects.create(
            name='Lifter',
            trophy_type=Trophy.TYPE_VOLUME,
            checker_class='volume',
            checker_params={'kg': 5000},
            is_active=True,
            is_progressive=True,
        )

        self.unstoppable_trophy = Trophy.objects.create(
            name='Unstoppable',
            trophy_type=Trophy.TYPE_SEQUENCE,
            checker_class='streak',
            checker_params={'days': 30},
            is_active=True,
            is_progressive=True,
        )

        self.personal_record_trophy = Trophy.objects.create(
            name='Personal Record',
            trophy_type=Trophy.TYPE_OTHER,
            checker_class='personal_record',
            checker_params={},
            is_active=True,
            is_repeatable=True,
        )

    def test_first_workout_earns_beginner_trophy(self):
        """Test that completing first workout earns Beginner trophy"""
        # Create user statistics
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user, defaults={'total_workouts': 0}
        )

        # Verify no trophies earned yet
        self.assertEqual(UserTrophy.objects.filter(user=self.user).count(), 0)

        # Simulate first workout
        stats.total_workouts = 1
        stats.save()

        # Evaluate trophies
        awarded = TrophyService.evaluate_all_trophies(self.user)

        # Should earn Beginner trophy
        self.assertEqual(len(awarded), 1)
        self.assertEqual(awarded[0].trophy, self.beginner_trophy)

    def test_personal_record_not_awarded_if_no_pr(self):
        """Only awards the Personal Record trophy if the log is a PR"""
        UserTrophy.objects.filter(user=self.user).delete()
        exercise = Exercise.objects.create(category=ExerciseCategory.objects.create(name='pr_cat'))

        # first log = PR
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=10, weight=100)
        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 1)

        # not a PR
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=10, weight=100)
        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 1)

        # not a PR
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=10, weight=90)
        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 1)

        # not a PR
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=5, weight=101)
        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 1)

        # PR
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=11, weight=100)
        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 2)

    def test_personal_record_awarded_on_log_creation(self):
        """Creating a new WorkoutLog which is a PR awards the Personal Record trophy"""
        UserTrophy.objects.filter(user=self.user).delete()

        exercise = Exercise.objects.create(category=ExerciseCategory.objects.create(name='pr_cat'))
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=10, weight=100)

        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 1)

        context = pr_trophies.first().context_data
        self.assertIsNotNone(context)

    def test_personal_record_not_awarded_when_user_disabled_trophies(self):
        """No Personal Record is awarded on log creation if the user disabled trophies"""
        UserTrophy.objects.filter(user=self.user).delete()
        self.user.userprofile.trophies_enabled = False
        self.user.userprofile.save()

        exercise = Exercise.objects.create(category=ExerciseCategory.objects.create(name='pr_cat'))
        WorkoutLog.objects.create(user=self.user, exercise=exercise, repetitions=10, weight=100)

        pr_trophies = UserTrophy.objects.filter(user=self.user, trophy=self.personal_record_trophy)
        self.assertEqual(pr_trophies.count(), 0)

    def test_lifting_5000kg_earns_lifter_trophy(self):
        """Test that lifting 5000kg total earns Lifter trophy"""
        # Create user statistics
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_workouts': 10,
                'total_weight_lifted': Decimal('4999'),
            },
        )

        # Evaluate - should not earn yet
        awarded = TrophyService.evaluate_all_trophies(self.user)
        lifter_awards = [a for a in awarded if a.trophy == self.lifter_trophy]
        self.assertEqual(len(lifter_awards), 0)

        # Lift one more kg
        stats.total_weight_lifted = Decimal('5000')
        stats.save()

        # Evaluate again
        awarded = TrophyService.evaluate_all_trophies(self.user)
        lifter_awards = [a for a in awarded if a.trophy == self.lifter_trophy]

        # Should now earn Lifter trophy
        self.assertEqual(len(lifter_awards), 1)

    def test_30_day_streak_earns_unstoppable_trophy(self):
        """Test that 30-day workout streak earns Unstoppable trophy"""
        # Create user statistics
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_workouts': 30,
                'current_streak': 29,
                'last_workout_date': datetime.date.today(),
            },
        )

        # Evaluate - should not earn yet (only 29 days)
        awarded = TrophyService.evaluate_all_trophies(self.user)
        unstoppable_awards = [a for a in awarded if a.trophy == self.unstoppable_trophy]
        self.assertEqual(len(unstoppable_awards), 0)

        # Extend streak to 30 days
        stats.current_streak = 30
        stats.save()

        # Evaluate again
        awarded = TrophyService.evaluate_all_trophies(self.user)
        unstoppable_awards = [a for a in awarded if a.trophy == self.unstoppable_trophy]

        # Should now earn Unstoppable trophy
        self.assertEqual(len(unstoppable_awards), 1)

    def test_multiple_trophies_earned_together(self):
        """Test user can earn multiple trophies at once"""
        # Create user statistics with conditions for multiple trophies
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_workouts': 1,  # Qualifies for Beginner
                'total_weight_lifted': Decimal('5000'),  # Qualifies for Lifter
                'current_streak': 30,  # Qualifies for Unstoppable
            },
        )

        # Evaluate all trophies
        awarded = TrophyService.evaluate_all_trophies(self.user)

        # Should earn all three trophies
        self.assertEqual(len(awarded), 3)

        trophy_ids = {a.trophy.id for a in awarded}
        self.assertIn(self.beginner_trophy.id, trophy_ids)
        self.assertIn(self.lifter_trophy.id, trophy_ids)
        self.assertIn(self.unstoppable_trophy.id, trophy_ids)

    def test_progressive_trophy_shows_partial_progress(self):
        """Test progressive trophies show partial progress"""
        # Create user statistics
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_weight_lifted': Decimal('2500'),  # 50% of 5000kg
            },
        )

        # Get progress for all trophies
        progress_list = TrophyService.get_all_trophy_progress(self.user)

        # Find Lifter trophy progress
        lifter_progress = next(
            (p for p in progress_list if p['trophy'].id == self.lifter_trophy.id), None
        )

        self.assertIsNotNone(lifter_progress)
        self.assertEqual(lifter_progress['progress'], 50.0)
        self.assertFalse(lifter_progress['is_earned'])
        self.assertEqual(lifter_progress['current_value'], 2500)
        self.assertEqual(lifter_progress['target_value'], 5000)

    def test_get_all_trophy_progress_excludes_repeatable_by_default(self):
        """Repeatable (PR) trophies are excluded from progress by default"""
        progress_list = TrophyService.get_all_trophy_progress(self.user)

        pr_in_list = any(p['trophy'].id == self.personal_record_trophy.id for p in progress_list)
        self.assertFalse(pr_in_list)

    def test_get_all_trophy_progress_includes_repeatable_when_requested(self):
        """Repeatable (PR) trophies are included when include_repeatable=True"""
        progress_list = TrophyService.get_all_trophy_progress(self.user, include_repeatable=True)

        pr_in_list = any(p['trophy'].id == self.personal_record_trophy.id for p in progress_list)
        self.assertTrue(pr_in_list)

    def test_get_all_trophy_progress_include_repeatable_keeps_earned_trophies(self):
        """With include_repeatable=True, earned trophies of both kinds are marked earned"""
        TrophyService.award_trophy(self.user, self.beginner_trophy)
        TrophyService.award_trophy(self.user, self.personal_record_trophy)

        progress_list = TrophyService.get_all_trophy_progress(self.user, include_repeatable=True)
        earned = {p['trophy'].id: p['is_earned'] for p in progress_list}

        self.assertTrue(earned[self.beginner_trophy.id])
        self.assertTrue(earned[self.personal_record_trophy.id])
        self.assertFalse(earned[self.lifter_trophy.id])

    def test_trophy_not_awarded_twice(self):
        """Test same trophy is not awarded twice"""
        # Create user statistics
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_workouts': 1,
            },
        )

        # Evaluate and earn Beginner trophy
        awarded1 = TrophyService.evaluate_all_trophies(self.user)
        self.assertEqual(len(awarded1), 1)

        # Do more workouts
        stats.total_workouts = 10
        stats.save()

        # Evaluate again
        awarded2 = TrophyService.evaluate_all_trophies(self.user)

        # Should not award Beginner again (already earned)
        self.assertEqual(len(awarded2), 0)
        self.assertEqual(
            UserTrophy.objects.filter(user=self.user, trophy=self.beginner_trophy).count(), 1
        )

    def test_statistics_service_updates_correctly(self):
        """Test that statistics service updates all fields correctly"""
        # Update statistics (with no workout data in test DB)
        stats = UserStatisticsService.update_statistics(self.user)

        # Verify stats were created and initialized
        self.assertIsNotNone(stats)
        self.assertEqual(stats.total_workouts, 0)
        self.assertEqual(stats.total_weight_lifted, Decimal('0'))
        self.assertEqual(stats.current_streak, 0)
        self.assertEqual(stats.longest_streak, 0)

    def test_hidden_trophy_not_visible_until_earned(self):
        """Test hidden trophies are not visible until earned"""
        # Create a hidden trophy
        hidden_trophy = Trophy.objects.create(
            name='Secret Achievement',
            trophy_type=Trophy.TYPE_COUNT,
            checker_class='workout_count_based',
            checker_params={'count': 100},
            is_active=True,
            is_hidden=True,
        )

        # Get progress without including hidden
        progress_list = TrophyService.get_all_trophy_progress(self.user, include_hidden=False)

        # Hidden trophy should not be in list
        trophy_ids = [p['trophy'].id for p in progress_list]
        self.assertNotIn(hidden_trophy.id, trophy_ids)

        # Award the hidden trophy
        UserTrophy.objects.create(user=self.user, trophy=hidden_trophy)

        # Get progress again
        progress_list = TrophyService.get_all_trophy_progress(self.user, include_hidden=False)

        # Hidden trophy should now be visible
        trophy_ids = [p['trophy'].id for p in progress_list]
        self.assertIn(hidden_trophy.id, trophy_ids)

    def test_inactive_trophy_not_evaluated(self):
        """Test inactive trophies are not evaluated"""
        # Create user statistics that would qualify for trophy
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_workouts': 1,
            },
        )

        # Deactivate the Beginner trophy
        self.beginner_trophy.is_active = False
        self.beginner_trophy.save()

        # Evaluate trophies
        awarded = TrophyService.evaluate_all_trophies(self.user)

        # Should not earn the inactive trophy
        beginner_awards = [a for a in awarded if a.trophy == self.beginner_trophy]
        self.assertEqual(len(beginner_awards), 0)

    def test_reevaluate_trophies_for_multiple_users(self):
        """Test re-evaluating trophies for multiple users"""
        user2 = User.objects.get(username='test')

        # Create statistics for both users
        UserStatistics.objects.get_or_create(user=self.user, defaults={'total_workouts': 1})
        UserStatistics.objects.get_or_create(user=user2, defaults={'total_workouts': 1})

        # Set recent login for both
        # Django
        from django.utils import timezone

        self.user.last_login = timezone.now()
        self.user.save()
        user2.last_login = timezone.now()
        user2.save()

        # Re-evaluate all trophies
        results = TrophyService.reevaluate_trophies()

        # Both users should be checked and earn Beginner trophy
        self.assertEqual(results['users_checked'], 2)
        self.assertEqual(results['trophies_awarded'], 2)

        # Verify both users have the trophy
        self.assertTrue(
            UserTrophy.objects.filter(user=self.user, trophy=self.beginner_trophy).exists()
        )
        self.assertTrue(UserTrophy.objects.filter(user=user2, trophy=self.beginner_trophy).exists())

    def test_complete_user_journey(self):
        """Test complete user journey: signup -> workouts -> earn trophies"""
        # Day 1: New user, first workout
        stats, _ = UserStatistics.objects.get_or_create(
            user=self.user,
            defaults={
                'total_workouts': 1,
                'total_weight_lifted': Decimal('100'),
                'current_streak': 1,
                'last_workout_date': datetime.date.today(),
            },
        )

        awarded = TrophyService.evaluate_all_trophies(self.user)
        # Should earn Beginner
        self.assertEqual(len(awarded), 1)
        self.assertEqual(awarded[0].trophy.name, 'Beginner')

        # Week 1-4: Consistent workouts, building volume
        stats.total_workouts = 20
        stats.total_weight_lifted = Decimal('2500')
        stats.current_streak = 20
        stats.save()

        # Check progress
        progress_list = TrophyService.get_all_trophy_progress(self.user)
        lifter_progress = next(p for p in progress_list if p['trophy'].id == self.lifter_trophy.id)
        self.assertEqual(lifter_progress['progress'], 50.0)  # Halfway to Lifter

        # Month 2: Reach 5000kg
        stats.total_weight_lifted = Decimal('5000')
        stats.save()

        awarded = TrophyService.evaluate_all_trophies(self.user)
        # Should earn Lifter (Beginner already earned)
        lifter_awards = [a for a in awarded if a.trophy.name == 'Lifter']
        self.assertEqual(len(lifter_awards), 1)

        # Month 2: Complete 30-day streak
        stats.current_streak = 30
        stats.save()

        awarded = TrophyService.evaluate_all_trophies(self.user)
        # Should earn Unstoppable
        unstoppable_awards = [a for a in awarded if a.trophy.name == 'Unstoppable']
        self.assertEqual(len(unstoppable_awards), 1)

        # Verify final trophy count
        total_trophies = UserTrophy.objects.filter(user=self.user).count()
        self.assertEqual(total_trophies, 3)  # Beginner, Lifter, Unstoppable


class UserDeletionTestCase(WgerTestCase):
    """
    Deleting a user with workout history must not be broken by the trophies
    statistics signals
    """

    def test_delete_user_does_not_recreate_statistics(self):
        """
        Deleting a user does not leave an orphaned UserStatistics row.

        The post_delete signals on WorkoutLog/WorkoutSession must not recreate
        a statistics row for the user being deleted, which would orphan it and
        break the deletion transaction's foreign key check.
        """
        user = User.objects.create_user('to_delete', 'to_delete@example.com', 'pass')
        exercise = Exercise.objects.create(category=ExerciseCategory.objects.create(name='cat'))

        WorkoutSession.objects.create(
            user=user, datetime_start=datetime.datetime(2024, 1, 1, tzinfo=datetime.timezone.utc)
        )
        WorkoutLog.objects.create(user=user, exercise=exercise, repetitions=10, weight=100)

        # The statistics row is already gone when the workout-deletion signals
        UserStatistics.objects.filter(user=user).delete()

        user_id = user.pk
        user.delete()

        self.assertFalse(User.objects.filter(pk=user_id).exists())
        self.assertFalse(UserStatistics.objects.filter(user_id=user_id).exists())


class LoadDataSignalGuardTestCase(WgerTestCase):
    """
    Fixture loading (loaddata) fires post_save with raw=True. The trophy and
    statistics side effects must be skipped on those raw saves.
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.exercise = Exercise.objects.create(
            category=ExerciseCategory.objects.create(name='raw_cat')
        )

        Trophy.objects.all().delete()
        Trophy.objects.create(
            name='Personal Record',
            trophy_type=Trophy.TYPE_OTHER,
            checker_class='personal_record',
            checker_params={},
            is_active=True,
            is_repeatable=True,
        )

    def test_raw_workout_log_save_skips_trophy_and_statistics(self):
        """A raw WorkoutLog save awards no trophy and creates no statistics row"""
        log = WorkoutLog.objects.create(
            user=self.user, exercise=self.exercise, repetitions=10, weight=100
        )

        # Discard side effects produced by the normal (non-raw) create above.
        UserTrophy.objects.filter(user=self.user).delete()
        UserStatistics.objects.filter(user=self.user).delete()

        # Replay the save as loaddata would: raw=True.
        workout_log_saved(sender=WorkoutLog, instance=log, created=True, raw=True)

        self.assertFalse(UserTrophy.objects.filter(user=self.user).exists())
        self.assertFalse(UserStatistics.objects.filter(user=self.user).exists())

    def test_raw_workout_session_save_skips_statistics(self):
        """A raw WorkoutSession save creates no statistics row"""
        session = WorkoutSession.objects.create(
            user=self.user,
            datetime_start=datetime.datetime(2024, 1, 1, tzinfo=datetime.timezone.utc),
        )

        UserStatistics.objects.filter(user=self.user).delete()

        workout_session_saved(sender=WorkoutSession, instance=session, created=True, raw=True)

        self.assertFalse(UserStatistics.objects.filter(user=self.user).exists())


class TrophySignalHandlingTestCase(WgerTestCase):
    """
    Tests the Celery branch and the error handling of the workout signal handlers
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='admin')
        self.exercise = Exercise.objects.create(
            category=ExerciseCategory.objects.create(name='signal_cat')
        )

    def create_session(self) -> WorkoutSession:
        return WorkoutSession.objects.create(
            user=self.user,
            datetime_start=datetime.datetime(2024, 1, 1, 10, tzinfo=datetime.timezone.utc),
        )

    def create_log(self) -> WorkoutLog:
        return WorkoutLog.objects.create(
            user=self.user, exercise=self.exercise, repetitions=10, weight=100
        )

    @mock.patch('wger.trophies.signals.TrophyService.evaluate_all_trophies')
    @mock.patch('wger.trophies.signals.evaluate_user_trophies_task')
    def test_celery_queues_the_evaluation(self, task, evaluate):
        """With Celery the evaluation is queued for the user instead of run inline"""
        with mock.patch.dict(settings.WGER_SETTINGS, {'USE_CELERY': True}):
            self.create_session()

        task.delay.assert_called_once_with(self.user.id)
        evaluate.assert_not_called()

    @mock.patch(
        'wger.trophies.signals.TrophyService.evaluate_all_trophies',
        side_effect=RuntimeError('boom'),
    )
    def test_failing_evaluation_does_not_block_the_save(self, evaluate):
        """An error in the inline trophy evaluation is logged, the session is saved"""
        with self.assertLogs('wger.trophies.signals', 'ERROR') as logs:
            session = self.create_session()

        self.assertIn(f'Error evaluating trophies for user {self.user.id}', logs.output[0])
        evaluate.assert_called_once_with(self.user)
        self.assertTrue(WorkoutSession.objects.filter(pk=session.pk).exists())

    @mock.patch(
        'wger.trophies.signals.UserStatisticsService.increment_workout',
        side_effect=RuntimeError('boom'),
    )
    def test_failing_statistics_do_not_block_creating(self, increment):
        """An error in the statistics update is logged, new logs and sessions are saved"""
        with self.assertLogs('wger.trophies.signals', 'ERROR'):
            log = self.create_log()
        with self.assertLogs('wger.trophies.signals', 'ERROR'):
            session = self.create_session()

        increment.assert_any_call(user=self.user, workout_log=log)
        increment.assert_any_call(user=self.user, session=session)
        self.assertTrue(WorkoutLog.objects.filter(pk=log.pk).exists())
        self.assertTrue(WorkoutSession.objects.filter(pk=session.pk).exists())

    @mock.patch(
        'wger.trophies.signals.UserStatisticsService.update_statistics',
        side_effect=RuntimeError('boom'),
    )
    def test_failing_statistics_do_not_block_editing(self, update):
        """An error in the recalculation after an edit is logged, the edit is saved"""
        log = self.create_log()
        log.repetitions = 12
        with self.assertLogs('wger.trophies.signals', 'ERROR'):
            log.save()

        update.assert_called_once_with(self.user)
        self.assertEqual(WorkoutLog.objects.get(pk=log.pk).repetitions, 12)

    @mock.patch(
        'wger.trophies.signals.UserStatisticsService.handle_workout_deletion',
        side_effect=RuntimeError('boom'),
    )
    def test_failing_statistics_do_not_block_deleting(self, handle_deletion):
        """An error in the recalculation after a delete is logged, logs and sessions are deleted"""
        log = self.create_log()
        session = self.create_session()

        with self.assertLogs('wger.trophies.signals', 'ERROR'):
            log.delete()
        with self.assertLogs('wger.trophies.signals', 'ERROR'):
            session.delete()

        self.assertEqual(handle_deletion.call_count, 2)
        self.assertFalse(WorkoutLog.objects.filter(pk=log.pk).exists())
        self.assertFalse(WorkoutSession.objects.filter(pk=session.pk).exists())
