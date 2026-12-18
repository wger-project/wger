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
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

# Django
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

# wger
from wger.utils.validators import validate_iso_date


class ValidateIsoDateTestCase(SimpleTestCase):
    def test_valid_dates_are_accepted(self):
        """ISO-8601 dates and datetimes pass validation"""
        for value in ('2026-04-01', '2026-04-01T00:00:00Z', '2024-02-29'):
            with self.subTest(value=value):
                validate_iso_date(value)

    def test_invalid_values_raise_validation_error(self):
        """Impossible dates and non-ISO strings are rejected as validation errors"""
        for value in ('2026-02-30', '2026-13-01', '2026-04-01T25:00:00Z', 'not a date'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_iso_date(value)
