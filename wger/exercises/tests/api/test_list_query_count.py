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
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

# wger
from wger.core.tests.base_testcase import WgerTestCase


class ListQueryCountTestCase(WgerTestCase):
    """
    Tests that the query count of the exercise listings does not grow with the rows
    """

    def get_queries(self, url_name: str, limit: int) -> list[str]:
        url = reverse(url_name)
        # Some listings are cached as a whole, both requests start cold
        cache.clear()
        with CaptureQueriesContext(connection) as context:
            response = self.client.get(url, {'limit': limit})
        self.assertEqual(response.status_code, 200)
        self.rows = len(response.json()['results'])

        # The license author history is still read per object
        return [q['sql'] for q in context.captured_queries if 'historical' not in q['sql']]

    def assert_constant_queries(self, url_name: str):
        short_list = self.get_queries(url_name, 1)
        long_list = self.get_queries(url_name, 50)

        self.assertGreater(self.rows, 1)
        self.assertEqual(len(long_list), len(short_list))

    def test_exercise(self):
        """
        Muscles and equipment are not read per exercise
        """
        self.assert_constant_queries('exercise-list')

    def test_exercise_image(self):
        """
        The exercise is not read per image
        """
        self.assert_constant_queries('exerciseimage-list')

    def test_exercise_video(self):
        """
        The exercise is not read per video
        """
        self.assert_constant_queries('video-list')
