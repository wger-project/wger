# -*- coding: utf-8 -*-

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
import logging
import uuid

# Django
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.http import HttpRequest

# wger
from wger.manager.generators import (
    generate_routines,
    generate_workout_diary,
)
from wger.measurements.generators import (
    generate_body_weight,
    generate_measurement_categories,
    generate_measurements,
)
from wger.nutrition.generators import generate_nutrition_plans


logger = logging.getLogger(__name__)


def create_temporary_user(request: HttpRequest):
    """
    Creates a temporary user
    """
    username = uuid.uuid4().hex[:-2]
    password = uuid.uuid4().hex[:-2]
    email = ''

    user = User.objects.create_user(username, email, password)
    user.save()
    user_profile = user.userprofile
    user_profile.is_temporary = True
    user_profile.age = 25
    user_profile.height = 175
    user_profile.save()
    user = authenticate(request=request, username=username, password=password)
    return user


def create_demo_entries(user):
    """
    Creates some demo data for temporary users
    """
    generate_routines(user, 4)
    generate_workout_diary(user, weeks=8)
    generate_body_weight(user, 40)
    generate_nutrition_plans(user, 5, nr_diary_entries=3)
    generate_measurement_categories(user, 4)
    generate_measurements(user, 10)
