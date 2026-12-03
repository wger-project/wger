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
import random

# Django
from django.contrib.auth.models import User
from django.utils import timezone

# wger
from wger.measurements.models import (
    Category,
    Measurement,
)


DUMMY_CATEGORIES = [
    {'name': 'Biceps', 'unit': 'cm'},
    {'name': 'Quads', 'unit': 'cm'},
    {'name': 'Body fat', 'unit': '%'},
    {'name': 'Smartness', 'unit': 'IQ'},
    {'name': 'Hotness', 'unit': '°C'},
    {'name': 'Strength', 'unit': 'KN'},
    {'name': 'Height', 'unit': 'cm'},
    {'name': 'Facebook friends', 'unit': ''},
    {'name': 'Tonnes moved', 'unit': 'T'},
    {'name': 'Weight of my dog', 'unit': 'lb'},
]


def generate_body_weight(user: User, nr_entries: int) -> list:
    """
    Creates one body weight entry per day, going back from now

    Days that already have an entry, in the user's time zone, are skipped.
    """
    base_weight = 80
    tz = user.userprofile.zone_info
    category = Category.get_or_create_body_weight(user, unit=user.userprofile.weight_unit)
    existing_days = {
        timezone.localtime(date, timezone=tz).date()
        for date in Measurement.objects.filter(category=category).values_list('date', flat=True)
    }

    new_entries = []
    for i in range(nr_entries):
        creation_date = timezone.now() - datetime.timedelta(days=i)
        if timezone.localtime(creation_date, timezone=tz).date() not in existing_days:
            new_entries.append(
                Measurement(
                    category=category,
                    value=base_weight + 0.5 * i + random.randint(1, 3),
                    date=creation_date,
                )
            )

    return Measurement.objects.bulk_create(new_entries)


def generate_measurement_categories(user: User, nr_categories: int) -> list:
    """
    Creates categories picked at random (with repetition) from DUMMY_CATEGORIES
    """
    categories = []
    for measurement_cat in random.choices(DUMMY_CATEGORIES, k=nr_categories):
        category = Category(name=measurement_cat['name'], unit=measurement_cat['unit'], user=user)
        category.save()
        categories.append(category)
    return categories


def generate_measurements(user: User, nr_measurements: int, categories=None) -> list:
    """
    Creates an entry every second day at midnight in the user's time zone

    Without categories, the user's own ones are filled. Official categories (body
    weight) have their own generator. Days that already have an entry are skipped.
    """
    if categories is None:
        categories = Category.objects.filter(user=user, is_official=False)

    tz = user.userprofile.zone_info
    today = timezone.localdate(timezone=tz)

    new_entries = []
    for category in categories:
        base_value = random.randint(10, 100)

        for i in range(nr_measurements):
            day = today - datetime.timedelta(days=2 * i)
            date = datetime.datetime.combine(day, datetime.time.min, tzinfo=tz)
            if Measurement.objects.filter(category=category, date=date).exists():
                continue

            new_entries.append(
                Measurement(
                    category=category,
                    value=base_value + 0.5 * i + random.randint(-20, 10),
                    date=date,
                )
            )

    return Measurement.objects.bulk_create(new_entries)
