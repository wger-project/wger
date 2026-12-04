# Standard Library
from unittest.mock import MagicMock

# Django
from django.conf import settings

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
    setup_periodic_tasks,
    update_ingredient_stats_task,
)


class IngredientStatsTaskTestCase(WgerTestCase):
    def setUp(self):
        super().setUp()

        # Create an ingredient with no existing usage or metadata.
        template = Ingredient.objects.get(name='Test ingredient 1')
        self.ingredient = Ingredient.objects.create(
            name='Stats task test ingredient',
            language=template.language,
            energy=100,
            protein=10,
            carbohydrates=10,
            fat=10,
        )
        self.plan = NutritionPlan.objects.filter(user__username='test').first()
        self.other_plan = NutritionPlan.objects.filter(user__username='admin').first()

    def test_distinct_users_and_meal_items(self):
        """Repeated logs by one user count once; meal items count separately."""
        for plan in (self.plan, self.plan, self.other_plan):
            LogItem.objects.create(
                plan=plan,
                ingredient=self.ingredient,
                amount=100,
            )

        meal = Meal.objects.create(plan=self.plan, order=0)
        for order in range(2):
            MealItem.objects.create(
                meal=meal,
                ingredient=self.ingredient,
                amount=100,
                order=order,
            )

        update_ingredient_stats_task()
        stats = IngredientStats.objects.get(ingredient=self.ingredient)

        self.assertEqual(stats.user_count, 2)
        self.assertEqual(stats.meal_item_count, 2)
        self.assertEqual(stats.score, 6.0)

    def test_unused_ingredient(self):
        """An ingredient without usage or metadata receives a zero score."""
        update_ingredient_stats_task()
        stats = IngredientStats.objects.get(ingredient=self.ingredient)

        self.assertEqual(stats.user_count, 0)
        self.assertEqual(stats.meal_item_count, 0)
        self.assertFalse(stats.has_image)
        self.assertFalse(stats.has_units)
        self.assertEqual(stats.score, 0.0)
        self.assertIsNotNone(stats.last_update)

    def test_metadata_bonuses(self):
        """An image and an extra weight unit each add their proposed bonus."""
        # A stored image path is sufficient; no image file is needed.
        Image.objects.create(
            ingredient=self.ingredient,
            image='ingredients/stats-test.jpg',
            size=100,
            width=1,
            height=1,
        )
        IngredientWeightUnit.objects.create(
            ingredient=self.ingredient,
            name='Slice',
            gram=30,
        )

        update_ingredient_stats_task()
        stats = IngredientStats.objects.get(ingredient=self.ingredient)

        self.assertTrue(stats.has_image)
        self.assertTrue(stats.has_units)
        self.assertEqual(stats.score, 1.0)

    def test_rerun_resets_removed_usage(self):
        """Rerunning updates existing rows and clears removed usage."""
        entry = LogItem.objects.create(
            plan=self.plan,
            ingredient=self.ingredient,
            amount=100,
        )
        update_ingredient_stats_task()
        original_count = IngredientStats.objects.count()
        stats = IngredientStats.objects.get(ingredient=self.ingredient)
        self.assertEqual(stats.user_count, 1)
        self.assertEqual(stats.score, 2.0)

        entry.delete()
        update_ingredient_stats_task()
        stats.refresh_from_db()

        self.assertEqual(IngredientStats.objects.count(), original_count)
        self.assertEqual(stats.user_count, 0)
        self.assertEqual(stats.score, 0.0)

    def test_multiple_batches(self):
        """Small batches still process every ingredient."""
        expected_ids = set(Ingredient.objects.values_list('pk', flat=True))

        processed = update_ingredient_stats_task(batch_size=2)

        self.assertEqual(processed, len(expected_ids))
        self.assertSetEqual(
            set(IngredientStats.objects.values_list('ingredient_id', flat=True)),
            expected_ids,
        )

    def test_daily_schedule_enabled(self):
        """Enabling statistics updates registers the daily task."""
        sender = MagicMock()
        with self.settings(
            WGER_SETTINGS={
                **settings.WGER_SETTINGS,
                'UPDATE_INGREDIENT_STATS_CELERY': True,
            }
        ):
            setup_periodic_tasks(sender)

        # Other background jobs may also be enabled.
        stats_calls = [
            call
            for call in sender.add_periodic_task.call_args_list
            if call.kwargs.get('name') == 'Update ingredient statistics'
        ]
        self.assertEqual(len(stats_calls), 1)
        call = stats_calls[0]
        self.assertEqual(call.args[0].hour, {3})
        self.assertEqual(call.args[0].minute, {0})
        self.assertEqual(call.args[1].task, update_ingredient_stats_task.name)

    def test_daily_schedule_disabled(self):
        """Disabling statistics updates does not schedule the statistics task."""
        sender = MagicMock()
        with self.settings(
            WGER_SETTINGS={
                **settings.WGER_SETTINGS,
                'UPDATE_INGREDIENT_STATS_CELERY': False,
            }
        ):
            setup_periodic_tasks(sender)

        stats_calls = [
            call
            for call in sender.add_periodic_task.call_args_list
            if call.kwargs.get('name') == 'Update ingredient statistics'
        ]
        self.assertEqual(stats_calls, [])

    def test_invalid_batch_size(self):
        """A batch size below one is rejected and no stats are written."""
        for batch_size in (0, -1):
            with self.assertRaises(ValueError):
                update_ingredient_stats_task(batch_size=batch_size)

        self.assertFalse(IngredientStats.objects.exists())

    def test_image_without_file_gets_no_bonus(self):
        """An image row with an empty path does not count as an image."""
        Image.objects.create(
            ingredient=self.ingredient,
            image='',
            size=0,
            width=0,
            height=0,
        )

        update_ingredient_stats_task()
        stats = IngredientStats.objects.get(ingredient=self.ingredient)

        self.assertFalse(stats.has_image)
        self.assertEqual(stats.score, 0.0)

    def test_same_user_in_two_plans_counts_once(self):
        """Logs from two plans of the same user count as one user."""
        second_plan = NutritionPlan.objects.create(
            user=self.plan.user,
            description='Second plan',
        )
        for plan in (self.plan, second_plan):
            LogItem.objects.create(plan=plan, ingredient=self.ingredient, amount=100)

        update_ingredient_stats_task()
        stats = IngredientStats.objects.get(ingredient=self.ingredient)

        self.assertEqual(stats.user_count, 1)
        self.assertEqual(stats.score, 2.0)
