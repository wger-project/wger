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

# Django
from django.contrib.auth.models import User
from django.core.management import call_command

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType


class MeasurementGeneratorTestCase(WgerTestCase):
    def test_generator_categories(self):
        # Arrange
        Category.objects.all().delete()

        # Act
        call_command(
            'dummy-generator-measurement-categories',
            '--nr-categories',
            10,
        )

        # Assert
        self.assertEqual(Category.objects.filter(user_id=1).count(), 10)

    def test_generator_entries(self):
        # Arrange
        Category.objects.all().delete()

        # Act
        call_command(
            'dummy-generator-measurement-categories',
            '--nr-categories',
            1,
        )
        call_command(
            'dummy-generator-measurements',
            '--nr-measurements',
            10,
        )

        # Assert
        self.assertEqual(Measurement.objects.filter(category__user_id=1).count(), 10)

    def test_generator_entries_are_midnight_in_the_user_time_zone(self):
        """Each entry is stored as the start of its day in the owner's time zone"""
        Category.objects.all().delete()
        user = User.objects.get(pk=1)
        user.userprofile.time_zone = 'America/New_York'
        user.userprofile.save()

        call_command('dummy-generator-measurement-categories', '--nr-categories', 1)
        call_command('dummy-generator-measurements', '--nr-measurements', 3, '--user-id', 1)

        tz = user.userprofile.zone_info
        entries = Measurement.objects.filter(category__user=user)
        self.assertEqual(entries.count(), 3)
        for entry in entries:
            self.assertEqual(entry.date.astimezone(tz).time(), datetime.time.min)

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
    def test_generator(self):
        # Arrange
        Measurement.objects.all().delete()

        # Act
        call_command('dummy-generator-body-weight', '--nr-entries', 100)

        # Assert
        self.assertEqual(Measurement.body_weight_for(1).count(), 100)
