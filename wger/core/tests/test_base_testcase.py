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
import unittest

# Django
from django.test import SimpleTestCase

# wger
from wger.core.tests.base_testcase import BaseTestCase


class BaseTestCaseTestCase(SimpleTestCase):
    """
    Tests the setup shared by all test cases
    """

    def test_info_logs_are_silenced_only_during_the_test(self):
        """INFO logs are off inside a test and on again for the tests that run after it"""
        disabled_level = []

        class Probe(BaseTestCase, SimpleTestCase):
            def test_probe(self):
                disabled_level.append(logging.root.manager.disable)

        result = unittest.TestResult()
        Probe('test_probe').run(result)

        self.assertTrue(result.wasSuccessful(), result.errors)
        self.assertEqual(disabled_level, [logging.INFO])
        self.assertEqual(logging.root.manager.disable, logging.NOTSET)
