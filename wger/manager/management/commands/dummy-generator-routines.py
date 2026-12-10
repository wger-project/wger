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
from wger.exercises.models import Exercise
from wger.manager.generators import generate_routines


class Command(BaseCommand):
    """
    Dummy generator for routines
    """

    help = 'Dummy generator for routines'

    def add_arguments(self, parser):
        parser.add_argument(
            '--routines',
            action='store',
            default=10,
            dest='nr_routines',
            type=int,
            help='The number of routines to create per user (default: 10)',
        )
        parser.add_argument(
            '--user-id',
            action='store',
            dest='user_id',
            type=int,
            help='Add only to the specified user-ID (default: all users)',
        )

    def handle(self, **options):
        self.stdout.write(f'** Generating {options["nr_routines"]} dummy routine(s) per user')

        users = (
            [User.objects.get(pk=options['user_id'])] if options['user_id'] else User.objects.all()
        )
        exercises = list(Exercise.objects.all())

        for user in users:
            self.stdout.write(f'- processing user {user.username}')
            generate_routines(user, options['nr_routines'], exercises)
