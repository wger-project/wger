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
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.core.management import call_command

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.nutrition.generators import generate_nutrition_plans
from wger.nutrition.models import (
    Ingredient,
    LogItem,
    Meal,
    MealItem,
    NutritionPlan,
)


class NutritionalPlansGeneratorTestCase(WgerTestCase):
    """
    Tests the nutritional plan generator
    """

    def test_plans_with_meals_and_diary(self):
        """Each plan gets four meals with 1 to 5 items and dates x entries log items"""
        NutritionPlan.objects.all().delete()
        user = User.objects.get(pk=1)

        plans = generate_nutrition_plans(user, 3, nr_diary_dates=2, nr_diary_entries=4)

        self.assertEqual(NutritionPlan.objects.filter(user=user).count(), 3)
        self.assertEqual(NutritionPlan.objects.exclude(user=user).count(), 0)
        for plan in plans:
            meals = Meal.objects.filter(plan=plan)
            self.assertEqual(meals.count(), 4)
            for meal in meals:
                self.assertTrue(1 <= MealItem.objects.filter(meal=meal).count() <= 5)
            self.assertEqual(LogItem.objects.filter(plan=plan).count(), 2 * 4)
            self.assertEqual(len(set(LogItem.objects.filter(plan=plan).values_list('datetime'))), 2)

    def test_only_the_given_ingredients_are_used(self):
        """Meal items and log items use the passed ingredients"""
        ingredient = Ingredient.objects.first()

        plan = generate_nutrition_plans(
            User.objects.get(pk=1),
            1,
            nr_diary_dates=1,
            nr_diary_entries=3,
            ingredients=[ingredient],
        )[0]

        used = set(MealItem.objects.filter(meal__plan=plan).values_list('ingredient', flat=True))
        used |= set(LogItem.objects.filter(plan=plan).values_list('ingredient', flat=True))
        self.assertEqual(used, {ingredient.id})


class NutritionalPlansGeneratorCommandTestCase(WgerTestCase):
    """
    Tests the dummy-generator-nutrition command
    """

    module = import_module('wger.nutrition.management.commands.dummy-generator-nutrition')

    def test_options_are_passed_on(self):
        """The plan and diary counts and the shared ingredients go to the generator"""
        ingredients = [Ingredient.objects.first()]

        with (
            mock.patch.object(self.module, 'random_ingredients', return_value=ingredients),
            mock.patch.object(self.module, 'generate_nutrition_plans') as mock_generate,
        ):
            call_command(
                'dummy-generator-nutrition',
                '--plans',
                10,
                '--user-id',
                1,
                '--diary-dates',
                2,
                '--diary-entries',
                3,
                stdout=StringIO(),
            )

        mock_generate.assert_called_once_with(
            User.objects.get(pk=1),
            10,
            nr_diary_dates=2,
            nr_diary_entries=3,
            ingredients=ingredients,
        )

    def test_created_plans_are_listed_with_verbosity_2(self):
        """At verbosity 2 every created plan is written out"""
        plan = NutritionPlan(description='Dummy nutritional plan - abcd')
        out = StringIO()

        with mock.patch.object(self.module, 'generate_nutrition_plans', return_value=[plan]):
            call_command('dummy-generator-nutrition', '--user-id', 1, verbosity=2, stdout=out)

        self.assertIn('created plan Dummy nutritional plan - abcd', out.getvalue())
