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
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.nutrition.models import (
    IngredientWeightUnit,
    Meal,
    MealItem,
    NutritionPlan,
)


def build_plan(user: User, items_per_meal: int, meals: int = 2) -> NutritionPlan:
    weight_unit = IngredientWeightUnit.objects.filter(ingredient_id=1).first()
    plan = NutritionPlan.objects.create(user=user)
    for meal_order in range(meals):
        meal = Meal.objects.create(plan=plan, order=meal_order + 1)
        for item_order in range(items_per_meal):
            MealItem.objects.create(
                meal=meal,
                ingredient_id=1,
                weight_unit=weight_unit,
                amount=100,
                order=item_order + 1,
            )
    return plan


class NutritionPlanInfoQueryCountTestCase(WgerTestCase):
    """
    The nutritionplaninfo endpoint must not issue a query per meal or meal item.
    """

    def _info_query_count(self, plan):
        url = reverse('nutritionplaninfo-detail', args=[plan.pk])
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return len(ctx.captured_queries)

    def test_query_count_independent_of_item_count(self):
        self.user_login('test')
        user = User.objects.get(username='test')

        # Same number of meals, different number of items per meal. With the
        # prefetch in place the query count must not grow with the items.
        count_few = self._info_query_count(build_plan(user, items_per_meal=1))
        count_many = self._info_query_count(build_plan(user, items_per_meal=5))

        self.assertEqual(count_few, count_many)

    def test_query_count_independent_of_meal_count(self):
        """
        The nutritional values of each meal reuse the prefetched items
        """
        self.user_login('test')
        user = User.objects.get(username='test')

        count_few = self._info_query_count(build_plan(user, items_per_meal=2, meals=1))
        count_many = self._info_query_count(build_plan(user, items_per_meal=2, meals=4))

        self.assertEqual(count_few, count_many)


class NutritionalValuesQueryCountTestCase(WgerTestCase):
    """
    Tests that calculating the nutritional values does not query per meal or item
    """

    def plan_query_count(self, plan: NutritionPlan) -> int:
        with CaptureQueriesContext(connection) as ctx:
            plan.get_nutritional_values()
        return len(ctx.captured_queries)

    def meal_query_count(self, meal: Meal) -> int:
        with CaptureQueriesContext(connection) as ctx:
            meal.get_nutritional_values()
        return len(ctx.captured_queries)

    def test_plan(self):
        """
        The query count of a plan does not grow with its meals and items
        """
        user = User.objects.get(username='test')
        small = build_plan(user, items_per_meal=1, meals=1)
        large = build_plan(user, items_per_meal=3, meals=4)

        self.assertEqual(self.plan_query_count(small), self.plan_query_count(large))

    def test_meal(self):
        """
        The query count of a meal does not grow with its items
        """
        user = User.objects.get(username='test')
        small = build_plan(user, items_per_meal=1, meals=1).meal_set.get()
        large = build_plan(user, items_per_meal=4, meals=1).meal_set.get()

        self.assertEqual(self.meal_query_count(small), self.meal_query_count(large))


class NutritionPlanInfoReadOnlyTestCase(WgerTestCase):
    """
    The nutritionplaninfo endpoint is read-only and must reject write methods.
    """

    def test_write_methods_are_rejected(self):
        self.user_login('test')
        list_url = reverse('nutritionplaninfo-list')

        for method in (self.client.post, self.client.put, self.client.patch, self.client.delete):
            response = method(list_url)
            self.assertEqual(response.status_code, 405)
