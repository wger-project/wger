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
from importlib import import_module
from io import StringIO
from unittest import mock

# Django
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.measurements.generators import (
    DUMMY_CATEGORIES,
    generate_body_weight,
    generate_measurement_categories,
    generate_measurements,
)
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType


class MeasurementGeneratorTestCase(WgerTestCase):
    """
    Tests the measurement generators
    """

    def setUp(self):
        super().setUp()
        Category.objects.all().delete()
        self.user = User.objects.get(pk=1)

    def test_categories_come_from_the_dummy_list(self):
        """The requested number of categories is created with names from the dummy list"""
        categories = generate_measurement_categories(self.user, 12)

        self.assertEqual(Category.objects.filter(user=self.user).count(), 12)
        names = {c['name'] for c in DUMMY_CATEGORIES}
        self.assertTrue(all(c.name in names for c in categories))

    def test_entries_fill_the_users_own_categories(self):
        """Every own category gets the entries, official ones are left out"""
        own = generate_measurement_categories(self.user, 2)
        body_weight = Category.get_or_create_body_weight(self.user, unit='kg')

        generate_measurements(self.user, 4)

        for category in own:
            self.assertEqual(category.measurement_set.count(), 4)
        self.assertFalse(body_weight.measurement_set.exists())

    def test_entries_only_in_the_given_categories(self):
        """With categories passed, the other categories stay empty"""
        first, second = generate_measurement_categories(self.user, 2)

        generate_measurements(self.user, 4, categories=[first])

        self.assertEqual(first.measurement_set.count(), 4)
        self.assertFalse(second.measurement_set.exists())

    def test_entries_are_midnight_every_second_day_in_the_user_time_zone(self):
        """Each entry is the start of its day in the owner's time zone, two days apart"""
        self.user.userprofile.time_zone = 'America/New_York'
        self.user.userprofile.save()
        generate_measurement_categories(self.user, 1)

        entries = generate_measurements(self.user, 3)

        tz = self.user.userprofile.zone_info
        today = timezone.localdate(timezone=tz)
        self.assertEqual(
            [e.date.astimezone(tz) for e in entries],
            [
                datetime.datetime.combine(today - datetime.timedelta(days=d), datetime.time.min, tz)
                for d in (0, 2, 4)
            ],
        )

    def test_existing_days_are_skipped(self):
        """A second run adds nothing for days that already have an entry"""
        generate_measurement_categories(self.user, 1)
        generate_measurements(self.user, 3)

        entries = generate_measurements(self.user, 5)

        self.assertEqual(len(entries), 2)
        self.assertEqual(Measurement.objects.filter(category__user=self.user).count(), 5)

    def test_generator_health_blood_pressure(self):
        """
        The health generator writes into the components of the group
        """
        # Act
        call_command(
            'dummy-generator-health-measurements',
            '--days',
            5,
            '--metrics',
            'blood_pressure',
        )

        # Assert
        group = Category.objects.get(user_id=1, metric_type=MetricType.BLOOD_PRESSURE)
        components = group.children.order_by('order')
        self.assertEqual(
            [c.metric_type for c in components],
            [MetricType.BLOOD_PRESSURE_SYSTOLIC, MetricType.BLOOD_PRESSURE_DIASTOLIC],
        )
        self.assertFalse(group.measurement_set.exists())
        self.assertTrue(all(c.measurement_set.exists() for c in components))

    def test_generator_health_heart_rate_is_a_daily_aggregate(self):
        """
        The default and --realistic write what the importer stores, one entry
        per day, rather than the raw samples the platform delivers
        """
        for options in ([], ['--realistic']):
            with self.subTest(options=options):
                Measurement.objects.all().delete()

                call_command(
                    'dummy-generator-health-measurements',
                    '--days',
                    5,
                    '--metrics',
                    'heart_rate',
                    *options,
                )

                category = Category.objects.get(user_id=1, metric_type=MetricType.HEART_RATE)
                self.assertEqual(category.measurement_set.count(), 6)

    def test_generator_health_raw_samples(self):
        """
        --raw-samples writes the platform volume, which is what the load tests
        need and what the importer never stores
        """
        # Arrange
        Measurement.objects.all().delete()

        # Act
        call_command(
            'dummy-generator-health-measurements',
            '--days',
            5,
            '--metrics',
            'heart_rate',
            '--raw-samples',
        )

        # Assert
        category = Category.objects.get(user_id=1, metric_type=MetricType.HEART_RATE)
        self.assertGreater(category.measurement_set.count(), 100)


class BodyWeightGeneratorTestCase(WgerTestCase):
    """
    Tests the body weight generator
    """

    def test_one_entry_per_day(self):
        """The entries go back one day each, starting today"""
        Measurement.objects.all().delete()
        user = User.objects.get(pk=1)

        entries = generate_body_weight(user, 5)

        self.assertEqual(Measurement.body_weight_for(user).count(), 5)
        dates = [e.date.date() for e in entries]
        today = timezone.now().date()
        self.assertEqual(dates, [today - datetime.timedelta(days=i) for i in range(5)])

    def test_days_with_an_entry_are_skipped(self):
        """A day of the user's time zone that has an entry, at any time, gets no second one"""
        Measurement.objects.all().delete()
        user = User.objects.get(pk=1)
        user.userprofile.time_zone = 'America/New_York'
        user.userprofile.save()
        tz = user.userprofile.zone_info
        # Still the 9th in New York, the day before is the start of daylight saving time
        now = datetime.datetime(2026, 3, 10, 3, 0, tzinfo=datetime.UTC)
        category = Category.get_or_create_body_weight(user, unit='kg')
        Measurement.objects.create(
            category=category,
            value=70,
            date=datetime.datetime(2026, 3, 8, 23, 30, tzinfo=tz),
        )

        with mock.patch('wger.measurements.generators.timezone.now', return_value=now):
            entries = generate_body_weight(user, 5)

        self.assertEqual(
            [timezone.localtime(e.date, tz).date() for e in entries],
            [datetime.date(2026, 3, d) for d in (9, 7, 6, 5)],
        )
        self.assertEqual(Measurement.body_weight_for(user).count(), 5)


class MeasurementGeneratorCommandTestCase(WgerTestCase):
    """
    Tests the measurement generator commands
    """

    categories_module = import_module(
        'wger.measurements.management.commands.dummy-generator-measurement-categories'
    )
    measurements_module = import_module(
        'wger.measurements.management.commands.dummy-generator-measurements'
    )
    body_weight_module = import_module(
        'wger.measurements.management.commands.dummy-generator-body-weight'
    )

    def test_categories_for_one_user(self):
        """The number of categories is passed on for the given user"""
        with mock.patch.object(
            self.categories_module, 'generate_measurement_categories'
        ) as mock_generate:
            call_command(
                'dummy-generator-measurement-categories',
                '--nr-categories',
                3,
                '--user-id',
                1,
                stdout=StringIO(),
            )

        mock_generate.assert_called_once_with(User.objects.get(pk=1), 3)

    def test_more_than_ten_categories_are_refused(self):
        """Above the maximum the command exits without creating anything"""
        with (
            mock.patch.object(
                self.categories_module, 'generate_measurement_categories'
            ) as mock_generate,
            mock.patch('sys.stdout', new_callable=StringIO),
            self.assertRaises(SystemExit),
        ):
            call_command('dummy-generator-measurement-categories', '--nr-categories', 11)

        mock_generate.assert_not_called()

    def test_measurements_for_all_users(self):
        """Without options every user's own categories are filled"""
        with mock.patch.object(self.measurements_module, 'generate_measurements') as mock_generate:
            call_command('dummy-generator-measurements', stdout=StringIO())

        self.assertEqual(
            mock_generate.call_args_list,
            [mock.call(user, 40, None) for user in User.objects.all()],
        )

    def test_measurements_for_one_category(self):
        """With a category ID only that category is filled, for its owner"""
        category = Category.objects.filter(user__isnull=False).first()

        with mock.patch.object(self.measurements_module, 'generate_measurements') as mock_generate:
            call_command(
                'dummy-generator-measurements',
                '--nr-measurements',
                5,
                '--category-id',
                str(category.pk),
                stdout=StringIO(),
            )

        mock_generate.assert_called_once_with(category.user, 5, [category])

    def test_category_of_another_user_is_refused(self):
        """A category that does not belong to the given user is an error"""
        category = Category.objects.filter(user__isnull=False).first()
        other = User.objects.exclude(pk=category.user_id).first()

        with (
            mock.patch.object(self.measurements_module, 'generate_measurements') as mock_generate,
            self.assertRaisesMessage(CommandError, 'another user'),
        ):
            call_command(
                'dummy-generator-measurements',
                '--category-id',
                str(category.pk),
                '--user-id',
                other.pk,
                stdout=StringIO(),
            )

        mock_generate.assert_not_called()

    def test_body_weight_for_one_user(self):
        """The number of entries is passed on for the given user"""
        with mock.patch.object(self.body_weight_module, 'generate_body_weight') as mock_generate:
            call_command(
                'dummy-generator-body-weight', '--nr-entries', 7, '--user-id', 1, stdout=StringIO()
            )

        mock_generate.assert_called_once_with(User.objects.get(pk=1), 7)
