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
from django.db import connection
from django.test import override_settings

# wger
from wger.core.tests.base_testcase import (
    WgerTestCase,
    requires_postgres,
)
from wger.nutrition.models import Ingredient


@requires_postgres
@override_settings(TESTING=False)
class ApproximateCountTestCase(WgerTestCase):
    """
    Tests the approximate count of the ingredients on PostgreSQL
    """

    def set_estimate(self, value: int):
        with connection.cursor() as cursor:
            cursor.execute(
                'UPDATE pg_class SET reltuples = %s WHERE relname = %s',
                [value, Ingredient._meta.db_table],
            )

    def test_estimate_of_the_table(self):
        """Without a filter the planner's estimate is returned"""
        self.set_estimate(12345)

        self.assertEqual(Ingredient.objects.count(), 12345)

    def test_never_analyzed_table_is_counted(self):
        """Without an estimate (-1) the rows are counted"""
        self.set_estimate(-1)

        self.assertEqual(Ingredient.objects.count(), Ingredient.objects.filter(pk__gt=0).count())
        self.assertGreater(Ingredient.objects.count(), 0)

    def test_filtered_queryset_is_counted(self):
        """With a filter the exact count is returned"""
        self.set_estimate(12345)

        self.assertEqual(
            Ingredient.objects.filter(pk__gt=0).count(),
            len(Ingredient.objects.filter(pk__gt=0)),
        )
