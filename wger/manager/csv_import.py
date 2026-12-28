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
Parser for routines in CSV files, independent of requests and the database

Each row is one exercise, or a rest day if it has no exercise.
"""

# Standard Library
import csv
import io
import re
from collections.abc import Iterator
from dataclasses import (
    dataclass,
    field,
)
from decimal import Decimal
from itertools import groupby

# Django
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

# wger
from wger.exercises.models import Translation
from wger.manager.consts import (
    MAX_IMPORT_ENTRIES,
    MAX_IMPORT_FILE_SIZE,
    RIR_OPTIONS,
    WEIGHT_UNIT_KG,
    WEIGHT_UNIT_LB,
)
from wger.manager.models import (
    Day,
    MaxRepetitionsConfig,
    RepetitionsConfig,
    RestConfig,
    RiRConfig,
    SetsConfig,
    SlotEntry,
    WeightConfig,
)


CSV_COLUMNS = (
    'day',
    'exercise',
    'sets',
    'reps',
    'reps_max',
    'weight',
    'weight_unit',
    'rir',
    'rest_seconds',
    'superset',
    'notes',
)
REQUIRED_COLUMNS = ('day', 'exercise', 'sets', 'reps')
DELIMITERS = (',', ';', '\t')
WEIGHT_UNITS = {'kg': WEIGHT_UNIT_KG, 'lb': WEIGHT_UNIT_LB, 'lbs': WEIGHT_UNIT_LB}

MODEL_FIELDS = {
    'day': Day._meta.get_field('name'),
    'exercise': Translation._meta.get_field('name'),
    'sets': SetsConfig._meta.get_field('value'),
    'reps': RepetitionsConfig._meta.get_field('value'),
    'reps_max': MaxRepetitionsConfig._meta.get_field('value'),
    'weight': WeightConfig._meta.get_field('value'),
    'rir': RiRConfig._meta.get_field('value'),
    'rest_seconds': RestConfig._meta.get_field('value'),
    'notes': SlotEntry._meta.get_field('comment'),
}
"""The model fields the columns are saved to, they define the allowed values"""

# Stricter than int() and Decimal(), which also accept e.g. 1_000, 1e3 or NaN.
# With at most two decimals, "1,000" is not mistaken for 1
INTEGER_REGEX = re.compile(r'[0-9]{1,9}')
DECIMAL_REGEX = re.compile(r'[0-9]{1,9}(?:[.,][0-9]{1,2})?')


@dataclass
class CsvError:
    """An error in the file, without a row if it concerns the whole file"""

    message: str
    row: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    column: str | None = None


class RoutineCsvException(Exception):
    """The file can't be imported, contains all errors that were found"""

    def __init__(self, errors: list[CsvError]):
        super().__init__('; '.join(error.message for error in errors))
        self.errors = errors


@dataclass
class CsvEntry:
    """An exercise with its starting values"""

    row: int
    exercise: str
    sets: int
    reps: Decimal
    reps_max: Decimal | None = None
    weight: Decimal | None = None
    weight_unit: int | None = None
    rir: Decimal | None = None
    rest_seconds: int | None = None
    notes: str = ''


@dataclass
class CsvDay:
    """A training day, slots with more than one entry are supersets"""

    name: str
    is_rest: bool = False
    slots: list[list[CsvEntry]] = field(default_factory=list)


@dataclass
class _Row:
    """A row of the file with its position"""

    number: int
    line_start: int
    line_end: int
    cells: dict[str, str]
    entry: CsvEntry | None = None

    @property
    def is_rest(self) -> bool:
        return not self.cells['exercise']

    def error(self, message: str, column: str | None = None) -> CsvError:
        return CsvError(message, self.number, self.line_start, self.line_end, column)


def parse_routine_csv(content: bytes) -> list[CsvDay]:
    """
    Read the days of a routine from the content of a CSV file

    Raises a RoutineCsvException with all errors if anything is invalid.
    """
    text = _decode(content)
    delimiter = _find_delimiter(text)
    records = _read_records(text, delimiter)
    _line_start, _line_end, header = next(records)
    columns = _parse_header(header)

    errors = []
    rows = []
    # Without all rows and cells it's not possible to tell if a superset is complete
    is_complete = True

    try:
        for number, (line_start, line_end, cells) in enumerate(records, 1):
            if number > MAX_IMPORT_ENTRIES:
                is_complete = False
                errors.append(
                    CsvError(
                        _('The file has more than %(limit)s rows.') % {'limit': MAX_IMPORT_ENTRIES}
                    )
                )
                break

            row = _Row(number, line_start, line_end, dict.fromkeys(CSV_COLUMNS, ''))
            # Without a column name there is no way to know where the value belongs
            if any(
                value and (index >= len(columns) or not columns[index])
                for index, value in enumerate(cells)
            ):
                is_complete = False
                errors.append(
                    row.error(
                        _(
                            'The row has more values than there are columns. '
                            'Texts with a separator need quotation marks.'
                        )
                    )
                )
                continue

            row.cells.update(
                (column, value) for column, value in zip(columns, cells, strict=False) if column
            )
            errors.extend(_validate_row(row))
            rows.append(row)
    except RoutineCsvException as e:
        is_complete = False
        errors.extend(e.errors)

    if not rows and not errors:
        errors.append(CsvError(_('The file has no rows.')))

    errors.extend(_validate_rest_days(rows))
    if is_complete:
        errors.extend(_validate_supersets(rows))

    if errors:
        # File errors last, they come after the rows that could be read
        raise RoutineCsvException(sorted(errors, key=lambda e: e.row or MAX_IMPORT_ENTRIES + 1))

    return _build_days(rows)


def _decode(content: bytes) -> str:
    if len(content) > MAX_IMPORT_FILE_SIZE:
        raise RoutineCsvException(
            [
                CsvError(
                    _('The file is larger than %(limit)s MB.')
                    % {'limit': MAX_IMPORT_FILE_SIZE // 1024**2}
                )
            ]
        )

    try:
        # Excel starts UTF-8 files with a byte order mark, utf-8-sig removes it
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = None

    if text is None or '\0' in text:
        raise RoutineCsvException(
            [CsvError(_('The file is not a UTF-8 text file. Save it as "CSV UTF-8".'))]
        )
    if not text.strip():
        raise RoutineCsvException([CsvError(_('The file is empty.'))])

    return text


def _find_delimiter(text: str) -> str:
    """The delimiter with which the first row contains the basic column names"""
    for delimiter in DELIMITERS:
        try:
            _line_start, _line_end, header = next(_read_records(text, delimiter))
        except (RoutineCsvException, StopIteration):
            continue
        if {'day', 'exercise'} <= {name.lower() for name in header}:
            return delimiter

    raise RoutineCsvException(
        [
            CsvError(
                _('The first row must contain the column names: %(columns)s')
                % {'columns': ', '.join(CSV_COLUMNS)}
            )
        ]
    )


def _read_records(text: str, delimiter: str) -> Iterator[tuple[int, int, list[str]]]:
    """Yields the first line, the last line and the cells of all rows that are not blank"""

    # strict, otherwise a missing quotation mark silently swallows the following rows
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True)
    while True:
        line_start = reader.line_num + 1
        try:
            cells = [cell.strip() for cell in next(reader)]
        except StopIteration:
            return
        except csv.Error:
            raise RoutineCsvException(
                [
                    CsvError(
                        _('The row can not be read, check its quotation marks.'),
                        line_start=line_start,
                        line_end=reader.line_num,
                    )
                ]
            )
        if any(cells):
            yield line_start, reader.line_num, cells


def _parse_header(header: list[str]) -> list[str]:
    columns = [name.lower() for name in header]
    errors = []

    # More names than this always include an unknown one, no need to list all of them
    for name in dict.fromkeys(columns[:MAX_IMPORT_ENTRIES]):
        if name and name not in CSV_COLUMNS:
            errors.append(CsvError(_('Unknown column "%(name)s".') % {'name': name}))
        elif name and columns.count(name) > 1:
            errors.append(CsvError(_('Duplicate column "%(name)s".') % {'name': name}))
    for name in REQUIRED_COLUMNS:
        if name not in columns:
            errors.append(CsvError(_('Missing column "%(name)s".') % {'name': name}))

    if errors:
        raise RoutineCsvException(errors)
    return columns


def _validate_row(row: _Row) -> list[CsvError]:
    """Checks all cells of a row and sets its entry if they are valid"""
    errors = []
    values = {}

    if not row.cells['day']:
        errors.append(row.error(_('Enter a day.'), 'day'))

    if row.is_rest:
        if any(value for column, value in row.cells.items() if column != 'day'):
            message = _(
                'Enter an exercise, or leave everything except the day empty for a rest day.'
            )
            errors.append(row.error(message, 'exercise'))
        columns = ('day',)
    else:
        columns = CSV_COLUMNS

    for column in columns:
        try:
            values[column] = _clean_cell(column, row.cells[column])
        except ValidationError as e:
            errors.append(row.error(' '.join(e.messages), column))

    if (
        values.get('reps') is not None
        and values.get('reps_max') is not None
        and values['reps_max'] < values['reps']
    ):
        errors.append(row.error(_('Must not be lower than reps.'), 'reps_max'))

    if not errors and not row.is_rest:
        del values['day'], values['superset']
        row.entry = CsvEntry(row=row.number, **values)
    return errors


def _clean_cell(column: str, value: str):
    """Converts the text of a cell, raises a ValidationError if it isn't valid"""
    if column == 'superset':
        return value

    if column == 'weight_unit':
        if value and value.lower() not in WEIGHT_UNITS:
            raise ValidationError(
                _('Unknown unit, use one of: %(units)s') % {'units': ', '.join(WEIGHT_UNITS)}
            )
        return WEIGHT_UNITS.get(value.lower())

    if column in ('day', 'exercise', 'notes'):
        if column == 'notes':
            value = value.replace('\r\n', '\n').replace('\r', '\n')
        else:
            value = ' '.join(value.split())
        # An empty day is reported separately, an empty exercise is a rest day
        return MODEL_FIELDS[column].clean(value, None) if value else value

    if not value:
        if column in REQUIRED_COLUMNS:
            raise ValidationError(_('Enter a value.'))
        return None

    if column == 'rir':
        try:
            return MODEL_FIELDS[column].clean(_normalize_decimal(value), None)
        except ValidationError:
            # The message of the model lists the options as a python list
            raise ValidationError(
                _('Enter a value from 0 to %(max)s in steps of 0.5.') % {'max': RIR_OPTIONS[-1]}
            )

    if column == 'weight':
        return MODEL_FIELDS[column].clean(_normalize_decimal(value), None)

    if not INTEGER_REGEX.fullmatch(value):
        if column in ('reps', 'reps_max'):
            message = _('Enter a whole number. For a range such as 8-12, use reps and reps_max.')
        elif column == 'rest_seconds':
            message = _('Enter the rest in whole seconds, e.g. 120.')
        else:
            message = _('Enter a whole number.')
        raise ValidationError(message)
    if column != 'rest_seconds' and int(value) == 0:
        raise ValidationError(_('Must be at least 1.'))
    return MODEL_FIELDS[column].clean(value, None)


def _normalize_decimal(value: str) -> str:
    if not DECIMAL_REGEX.fullmatch(value):
        raise ValidationError(_('Enter a number such as 62.5, without a unit.'))
    return value.replace(',', '.')


def _group_days(rows: list[_Row]) -> list[list[_Row]]:
    """Consecutive rows with the same day belong together, each rest day is separate"""
    return [
        list(group)
        for _key, group in groupby(
            rows,
            key=lambda row: (row.cells['day'].casefold(), row.number if row.is_rest else None),
        )
    ]


def _group_slots(rows: list[_Row]) -> list[list[_Row]]:
    """Consecutive rows with the same superset belong together, all others are separate"""
    return [
        list(group)
        for _key, group in groupby(
            rows,
            key=lambda row: row.cells['superset'].casefold() or row.number,
        )
    ]


def _validate_rest_days(rows: list[_Row]) -> list[CsvError]:
    """A rest day named like the training day next to it is more likely a missing exercise"""
    errors = []
    for index, row in enumerate(rows):
        # With other values the row was already reported
        if not row.is_rest or any(v for column, v in row.cells.items() if column != 'day'):
            continue

        neighbors = rows[max(index - 1, 0) : index] + rows[index + 1 : index + 2]
        if any(
            not other.is_rest and other.cells['day'].casefold() == row.cells['day'].casefold()
            for other in neighbors
        ):
            message = _('Enter an exercise, or use a different day name for a rest day.')
            errors.append(row.error(message, 'exercise'))
    return errors


def _validate_supersets(rows: list[_Row]) -> list[CsvError]:
    message = _(
        'A superset needs at least two consecutive rows with the same value, '
        'e.g. A and A instead of A1 and A2.'
    )
    return [
        slot[0].error(message, 'superset')
        for day in _group_days(rows)
        for slot in _group_slots(day)
        if len(slot) == 1 and slot[0].cells['superset'] and not slot[0].is_rest
    ]


def _build_days(rows: list[_Row]) -> list[CsvDay]:
    days = []
    for day in _group_days(rows):
        name = ' '.join(day[0].cells['day'].split())
        if day[0].is_rest:
            days.append(CsvDay(name=name, is_rest=True))
        else:
            slots = [[row.entry for row in slot] for slot in _group_slots(day)]
            days.append(CsvDay(name=name, slots=slots))
    return days
