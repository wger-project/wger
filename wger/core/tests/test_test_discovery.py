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
from pathlib import Path

# Django
from django.test import SimpleTestCase

# wger
import wger


class TestDiscoveryTestCase(SimpleTestCase):
    """
    Checks that the test runner can discover every test module
    """

    def test_test_directories_are_packages(self):
        """Every directory below a tests/ folder that holds test_*.py files has an __init__.py"""
        root = Path(wger.__file__).parent
        missing = sorted(
            str(directory.relative_to(root.parent))
            for directory in {path.parent for path in root.glob('*/tests/**/test_*.py')}
            if not (directory / '__init__.py').exists()
        )
        self.assertEqual(missing, [])
