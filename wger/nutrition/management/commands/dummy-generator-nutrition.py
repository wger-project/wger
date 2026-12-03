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
from django.core.management.base import BaseCommand

# wger
from wger.nutrition.generators import (
    generate_nutrition_plans,
    random_ingredients,
)


class Command(BaseCommand):
    """
    Dummy generator for nutritional plans
    """

    help = 'Dummy generator for nutritional plans'

    def add_arguments(self, parser):
        parser.add_argument(
            '--plans',
            action='store',
            default=10,
            dest='nr_plans',
            type=int,
            help='The number of nutritional plans to create per user (default: 10)',
        )
        parser.add_argument(
            '--diary-entries',
            action='store',
            default=20,
            dest='nr_diary_entries',
            type=int,
            help='The number of nutrition logs to create per day (default: 20)',
        )
        parser.add_argument(
            '--diary-dates',
            action='store',
            default=30,
            dest='nr_diary_dates',
            type=int,
            help='Number of dates in which to create logs (default: 30)',
        )
        parser.add_argument(
            '--user-id',
            action='store',
            dest='user_id',
            type=int,
            help='Add only to the specified user-ID (default: all users)',
        )

    def handle(self, **options):
        self.stdout.write(f'** Generating {options["nr_plans"]} dummy nutritional plan(s) per user')

        users = (
            [User.objects.get(pk=options['user_id'])] if options['user_id'] else User.objects.all()
        )
        ingredients = random_ingredients()

        for user in users:
            self.stdout.write(f'- processing user {user.username}')
            plans = generate_nutrition_plans(
                user,
                options['nr_plans'],
                nr_diary_dates=options['nr_diary_dates'],
                nr_diary_entries=options['nr_diary_entries'],
                ingredients=ingredients,
            )

            if int(options['verbosity']) >= 2:
                for plan in plans:
                    self.stdout.write(f'  created plan {plan.description}')
                    self.stdout.write(f'  created {options["nr_diary_dates"]} diary entries')
