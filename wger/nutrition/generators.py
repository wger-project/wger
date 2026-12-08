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
from random import (
    choice,
    randint,
)
from uuid import uuid4

# Django
from django.contrib.auth.models import User
from django.utils import timezone

# wger
from wger.nutrition.models import (
    Ingredient,
    LogItem,
    Meal,
    MealItem,
    NutritionPlan,
)


def random_ingredients() -> list:
    """
    Returns up to 100 random ingredients to build the dummy plans from
    """
    return list(Ingredient.objects.order_by('?').all()[:100])


def generate_nutrition_plans(
    user: User,
    nr_plans: int,
    nr_diary_dates: int = 30,
    nr_diary_entries: int = 20,
    ingredients: list | None = None,
) -> list:
    """
    Creates plans with four meals each and diary entries on random dates

    Pass the ingredients when calling this for many users, to load them only once.
    """
    if ingredients is None:
        ingredients = random_ingredients()
    meals_per_plan = 4

    plans = []
    diary_entries = []
    for _ in range(nr_plans):
        uid = str(uuid4()).split('-')
        start_date = datetime.date.today() - datetime.timedelta(days=randint(0, 100))
        plan = NutritionPlan(
            description=f'Dummy nutritional plan - {uid[1]}',
            creation_date=start_date,
            user=user,
        )
        plan.save()
        plans.append(plan)

        for i in range(meals_per_plan):
            order = 1
            meal = Meal(
                plan=plan,
                order=order,
                name=f'Dummy meal {i}',
                time=datetime.time(hour=randint(0, 23), minute=randint(0, 59)),
            )
            meal.save()

            for _ in range(randint(1, 5)):
                MealItem(
                    meal=meal,
                    ingredient=choice(ingredients),
                    weight_unit=None,
                    order=order,
                    amount=randint(10, 250),
                ).save()
                order = order + 1

        for _ in range(nr_diary_dates):
            date = timezone.now() - datetime.timedelta(
                days=randint(0, 100),
                hours=randint(0, 12),
                minutes=randint(0, 59),
            )
            for _ in range(nr_diary_entries):
                diary_entries.append(
                    LogItem(
                        plan=plan,
                        datetime=date,
                        ingredient=choice(ingredients),
                        weight_unit=None,
                        amount=randint(10, 300),
                    )
                )

    LogItem.objects.bulk_create(diary_entries)
    return plans
