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
import uuid

# Django
from django.contrib.auth.models import User
from django.core.management.base import (
    BaseCommand,
    CommandError,
)

# wger
from wger.measurements.generators import generate_measurements
from wger.measurements.models import Category


class Command(BaseCommand):
    """
    Dummy generator for measurement entries
    """

    help = 'Dummy generator for measurement entries'

    def add_arguments(self, parser):
        parser.add_argument(
            '--nr-measurements',
            action='store',
            default=40,
            dest='nr_measurements',
            type=int,
            help='The number of measurement entries per category (default: 40)',
        )
        parser.add_argument(
            '--category-id',
            action='store',
            dest='category_id',
            type=uuid.UUID,
            help='Add only to the specified measurement category ID, for its owner (default: all)',
        )
        parser.add_argument(
            '--user-id',
            action='store',
            dest='user_id',
            type=int,
            help='Add only to the specified user-ID (default: all users)',
        )

    def handle(self, **options):
        self.stdout.write(f'** Generating {options["nr_measurements"]} dummy measurements per user')

        users = (
            [User.objects.get(pk=options['user_id'])] if options['user_id'] else User.objects.all()
        )

        categories = None
        if options['category_id']:
            category = Category.objects.get(pk=options['category_id'])
            if options['user_id'] and category.user_id != options['user_id']:
                raise CommandError('The category belongs to another user')
            users = [category.user]
            categories = [category]

        for user in users:
            self.stdout.write(f'- processing user {user.username}')
            generate_measurements(user, options['nr_measurements'], categories)
