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
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

# Standard Library
import datetime
import math
from unittest.mock import MagicMock

# Django
from django.conf import settings
from django.test import SimpleTestCase
from django.utils import timezone

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.nutrition.models import (
    Image,
    Ingredient,
    IngredientStats,
    IngredientWeightUnit,
    LogItem,
    Meal,
    MealItem,
    NutritionPlan,
)
from wger.nutrition.tasks import (
    ingredient_score,
    ingredient_usage_weight,
    setup_periodic_tasks,
    update_ingredient_stats_task,
)


class IngredientScoreTestCase(SimpleTestCase):
    """The scoring formula on its own, without the database"""

    def test_needs_two_users(self):
        """Below two users there is no usage score, however recent the use."""
        self.assertEqual(ingredient_score(1, 1.0, False, False), 0.0)
        self.assertAlmostEqual(ingredient_score(2, 2.0, False, False), math.log(3))

    def test_threshold_uses_unweighted_users(self):
        """Two old users still pass the threshold even if their weight is below 2."""
        self.assertAlmostEqual(ingredient_score(2, 0.5, False, False), math.log(1.5))

    def test_weighted_users_are_capped(self):
        """More than 20 weighted users score the same as 20."""
        self.assertAlmostEqual(ingredient_score(50, 50.0, False, False), math.log(21))
        self.assertEqual(
            ingredient_score(50, 50.0, False, False),
            ingredient_score(21, 20.0, False, False),
        )

    def test_metadata_bonuses(self):
        """An image and units add 0.25 each."""
        self.assertAlmostEqual(ingredient_score(2, 2.0, True, True), math.log(3) + 0.5)
        self.assertAlmostEqual(ingredient_score(2, 2.0, True, False), math.log(3) + 0.25)

    def test_usage_weight_half_life(self):
        """A user's weight halves every 365 days, and a future date counts as today."""
        today = datetime.date(2026, 12, 1)
        self.assertEqual(ingredient_usage_weight(today, today), 1.0)
        self.assertAlmostEqual(
            ingredient_usage_weight(today - datetime.timedelta(days=365), today), 0.5
        )
        self.assertAlmostEqual(
            ingredient_usage_weight(today - datetime.timedelta(days=730), today), 0.25
        )
        self.assertEqual(ingredient_usage_weight(today + datetime.timedelta(days=3), today), 1.0)


class IngredientStatsTaskTestCase(WgerTestCase):
    def setUp(self):
        super().setUp()

        # An ingredient with no existing usage or metadata
        self.ingredient = self.create_ingredient('Stats task test ingredient')
        self.plan = NutritionPlan.objects.filter(user__username='test').first()
        self.other_plan = NutritionPlan.objects.filter(user__username='admin').first()
        self.now = timezone.now()
        self.today = self.now.date()

    def create_ingredient(self, name):
        template = Ingredient.objects.get(name='Test ingredient 1')
        return Ingredient.objects.create(
            name=name,
            language=template.language,
            energy=100,
            protein=10,
            carbohydrates=10,
            fat=10,
        )

    def log(self, plan, ingredient=None, days_ago=0):
        return LogItem.objects.create(
            plan=plan,
            ingredient=ingredient or self.ingredient,
            amount=100,
            datetime=self.now - datetime.timedelta(days=days_ago),
        )

    def add_to_plan(self, user, end=None, ingredient=None):
        plan = NutritionPlan.objects.create(user=user, description='Stats test plan', end=end)
        meal = Meal.objects.create(plan=plan, order=0)
        return MealItem.objects.create(
            meal=meal,
            ingredient=ingredient or self.ingredient,
            amount=100,
            order=0,
        )

    def stats(self):
        return IngredientStats.objects.get(ingredient=self.ingredient)

    def test_users_from_diary_and_plans_count_once(self):
        """Repeated logs and a plan by the same user count as one user."""
        self.log(self.plan)
        self.log(self.plan)
        self.add_to_plan(self.plan.user)
        self.add_to_plan(self.other_plan.user)

        update_ingredient_stats_task()
        stats = self.stats()

        self.assertEqual(stats.user_count, 2)
        self.assertAlmostEqual(stats.weighted_users, 2.0)
        self.assertAlmostEqual(stats.score, math.log(3))

    def test_same_user_in_two_plans_counts_once(self):
        """Logs from two plans of the same user count as one user."""
        second_plan = NutritionPlan.objects.create(user=self.plan.user, description='Second plan')
        self.log(self.plan)
        self.log(second_plan)
        self.log(self.other_plan)

        update_ingredient_stats_task()

        self.assertEqual(self.stats().user_count, 2)

    def test_single_user_gets_no_row(self):
        """An ingredient used by one person looks exactly like an unused one."""
        self.log(self.plan)
        self.add_to_plan(self.plan.user)

        update_ingredient_stats_task()

        self.assertFalse(IngredientStats.objects.filter(ingredient=self.ingredient).exists())

    def test_unused_ingredient_gets_no_row(self):
        """Ingredients nobody uses get no row, even with an image and units."""
        IngredientWeightUnit.objects.create(ingredient=self.ingredient, name='Slice', gram=30)

        update_ingredient_stats_task()

        self.assertFalse(IngredientStats.objects.filter(ingredient=self.ingredient).exists())

    def test_metadata_bonuses(self):
        """An image and an extra weight unit add 0.25 each to a used ingredient."""
        self.log(self.plan)
        self.log(self.other_plan)
        Image.objects.create(
            ingredient=self.ingredient,
            image='ingredients/stats-test.jpg',
            size=100,
            width=1,
            height=1,
        )
        IngredientWeightUnit.objects.create(ingredient=self.ingredient, name='Slice', gram=30)

        update_ingredient_stats_task()
        stats = self.stats()

        self.assertTrue(stats.has_image)
        self.assertTrue(stats.has_units)
        self.assertAlmostEqual(stats.score, math.log(3) + 0.5)

    def test_image_without_file_gets_no_bonus(self):
        """An image row with an empty path does not count as an image."""
        self.log(self.plan)
        self.log(self.other_plan)
        Image.objects.create(ingredient=self.ingredient, image='', size=0, width=0, height=0)

        update_ingredient_stats_task()
        stats = self.stats()

        self.assertFalse(stats.has_image)
        self.assertAlmostEqual(stats.score, math.log(3))

    def test_old_diary_entries_weigh_less(self):
        """A user whose last log is a year old counts half."""
        self.log(self.plan, days_ago=365)
        self.log(self.other_plan)

        update_ingredient_stats_task()
        stats = self.stats()

        self.assertEqual(stats.user_count, 2)
        self.assertAlmostEqual(stats.weighted_users, 1.5)
        self.assertAlmostEqual(stats.score, math.log(2.5))

    def test_most_recent_use_wins(self):
        """An old log does not lower the weight of a user with a recent one."""
        self.log(self.plan, days_ago=730)
        self.log(self.plan)
        self.log(self.other_plan)

        update_ingredient_stats_task()

        self.assertAlmostEqual(self.stats().weighted_users, 2.0)

    def test_future_diary_entry_counts_as_today(self):
        """A diary entry dated in the future is capped at now."""
        self.log(self.plan, days_ago=-30)
        self.log(self.other_plan)

        update_ingredient_stats_task()

        self.assertAlmostEqual(self.stats().weighted_users, 2.0)

    def test_running_plan_counts_as_today(self):
        """Plans without an end, or ending in the future, count as used today."""
        self.add_to_plan(self.plan.user, end=None)
        self.add_to_plan(self.other_plan.user, end=self.today + datetime.timedelta(days=10))

        update_ingredient_stats_task()

        self.assertAlmostEqual(self.stats().weighted_users, 2.0)

    def test_ended_plan_uses_its_end_date(self):
        """A plan that ended two years ago counts a quarter."""
        self.add_to_plan(self.plan.user, end=self.today - datetime.timedelta(days=730))
        self.log(self.other_plan)

        update_ingredient_stats_task()

        self.assertAlmostEqual(self.stats().weighted_users, 1.25)

    def test_row_removed_when_usage_drops(self):
        """Rerunning removes the row of an ingredient that fell below two users."""
        self.log(self.plan)
        entry = self.log(self.other_plan)
        update_ingredient_stats_task()
        self.assertTrue(IngredientStats.objects.filter(ingredient=self.ingredient).exists())

        entry.delete()
        update_ingredient_stats_task()

        self.assertFalse(IngredientStats.objects.filter(ingredient=self.ingredient).exists())

    def test_rerun_updates_existing_rows(self):
        """Rerunning replaces values instead of adding rows."""
        self.log(self.plan)
        self.log(self.other_plan, days_ago=365)
        update_ingredient_stats_task()
        count = IngredientStats.objects.count()

        self.log(self.other_plan)
        update_ingredient_stats_task()

        self.assertEqual(IngredientStats.objects.count(), count)
        self.assertAlmostEqual(self.stats().weighted_users, 2.0)

    def test_multiple_batches(self):
        """Small batches still score every used ingredient."""
        second = self.create_ingredient('Second stats task test ingredient')
        for ingredient in (self.ingredient, second):
            self.log(self.plan, ingredient=ingredient)
            self.log(self.other_plan, ingredient=ingredient)

        stored = update_ingredient_stats_task(batch_size=1)

        self.assertEqual(stored, IngredientStats.objects.count())
        self.assertTrue(IngredientStats.objects.filter(ingredient=self.ingredient).exists())
        self.assertTrue(IngredientStats.objects.filter(ingredient=second).exists())

    def test_invalid_batch_size(self):
        """A batch size below one is rejected and no stats are written."""
        for batch_size in (0, -1):
            with self.assertRaises(ValueError):
                update_ingredient_stats_task(batch_size=batch_size)

        self.assertFalse(IngredientStats.objects.exists())

    def stats_schedule_calls(self, enabled):
        sender = MagicMock()
        with self.settings(
            WGER_SETTINGS={
                **settings.WGER_SETTINGS,
                'UPDATE_INGREDIENT_STATS_CELERY': enabled,
            }
        ):
            setup_periodic_tasks(sender)

        # Other background jobs may also be enabled
        return [
            call
            for call in sender.add_periodic_task.call_args_list
            if call.kwargs.get('name') == 'Update ingredient statistics'
        ]

    def test_weekly_schedule_enabled(self):
        """Enabling statistics updates registers the task once a week."""
        stats_calls = self.stats_schedule_calls(enabled=True)

        self.assertEqual(len(stats_calls), 1)
        schedule, signature = stats_calls[0].args
        self.assertEqual(len(schedule.day_of_week), 1)
        self.assertEqual(len(schedule.hour), 1)
        self.assertEqual(len(schedule.minute), 1)
        self.assertEqual(signature.task, update_ingredient_stats_task.name)

    def test_weekly_schedule_disabled(self):
        """Disabling statistics updates does not schedule the task."""
        self.assertEqual(self.stats_schedule_calls(enabled=False), [])
