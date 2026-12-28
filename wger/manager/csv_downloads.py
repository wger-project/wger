#  This file is part of wger Workout Manager <https://github.com/wger-project>.
#
#  wger Workout Manager is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Affero General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  wger Workout Manager is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Affero General Public License for more details.
#
#  You should have received a copy of the GNU Affero General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""
CSV files that help users to prepare a routine for the import
"""

# Standard Library
import csv
from collections.abc import Iterable

# Django
from django.http import HttpResponse
from django.utils.formats import get_format
from django.utils.translation import gettext as _

# wger
from wger.exercises.models import Exercise
from wger.gym.helpers import sanitize_csv_cell
from wger.manager.csv_import import CSV_COLUMNS
from wger.manager.csv_preview import get_display_name


# No decimals, these are written differently depending on the language
TEMPLATE_ROWS = (
    ('Push', 'Bench Press', 3, 8, 12, 60, 'kg', 2, 120, '', 'Pause at chest'),
    ('Push', 'Lateral Raises', 3, 12, 15, 10, 'kg', '', 60, 'A', ''),
    ('Push', 'Triceps Pushdown', 3, 12, 15, 20, 'kg', '', 60, 'A', ''),
    ('Rest', '', '', '', '', '', '', '', '', '', ''),
    ('Pull', 'Pull-ups', 4, 6, 10, '', '', '', 120, '', ''),
)


def template_response() -> HttpResponse:
    """An example routine in the format of the import"""
    return _csv_response('wger-routine-template.csv', CSV_COLUMNS, TEMPLATE_ROWS)


def exercises_response() -> HttpResponse:
    """The names of all exercises, to copy them into the template"""
    exercises = Exercise.with_translations.select_related('category').prefetch_related(
        'translations__language', 'equipment'
    )
    rows = [
        (
            get_display_name({t.language.short_name: t.name for t in exercise.translations.all()}),
            _(exercise.category.name),
            ', '.join(_(equipment.name) for equipment in exercise.equipment.all()),
        )
        for exercise in exercises
    ]
    rows.sort(key=lambda row: row[0].casefold())
    return _csv_response('wger-exercises.csv', ('exercise', 'category', 'equipment'), rows)


def _csv_response(filename: str, header: Iterable[str], rows: Iterable[Iterable]) -> HttpResponse:
    # Excel only recognizes UTF-8 with a byte order mark, and where the comma is the
    # decimal separator it expects semicolons between the cells
    response = HttpResponse('\ufeff', content_type='text/csv; charset=utf-8')
    writer = csv.writer(response, delimiter=';' if get_format('DECIMAL_SEPARATOR') == ',' else ',')
    writer.writerow(header)
    writer.writerows([sanitize_csv_cell(value) for value in row] for row in rows)

    response['Content-Disposition'] = f'attachment; filename={filename}'
    response['Content-Length'] = len(response.content)
    return response
