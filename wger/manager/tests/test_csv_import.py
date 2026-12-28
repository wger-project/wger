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
from decimal import Decimal

# Django
from django.test import SimpleTestCase

# wger
from wger.manager.consts import (
    MAX_IMPORT_ENTRIES,
    MAX_IMPORT_FILE_SIZE,
    WEIGHT_UNIT_KG,
    WEIGHT_UNIT_LB,
)
from wger.manager.csv_import import (
    CSV_COLUMNS,
    CsvDay,
    CsvEntry,
    RoutineCsvException,
    parse_routine_csv,
)


HEADER = ','.join(CSV_COLUMNS)

ROUTINE = f"""{HEADER}
Push,Bench Press,3,8,12,62.5,kg,1.5,120,,Pause at chest
Push,Lateral Raises,3,12,15,10,lb,,60,A,
Push,Triceps Pushdown,3,12,,,,,,A,
Rest,,,,,,,,,,
Pull,Pull-ups,4,6,,,,,,,
"""

ROUTINE_DAYS = [
    CsvDay(
        name='Push',
        slots=[
            [
                CsvEntry(
                    row=1,
                    exercise='Bench Press',
                    sets=3,
                    reps=Decimal(8),
                    reps_max=Decimal(12),
                    weight=Decimal('62.5'),
                    weight_unit=WEIGHT_UNIT_KG,
                    rir=Decimal('1.5'),
                    rest_seconds=120,
                    notes='Pause at chest',
                )
            ],
            [
                CsvEntry(
                    row=2,
                    exercise='Lateral Raises',
                    sets=3,
                    reps=Decimal(12),
                    reps_max=Decimal(15),
                    weight=Decimal(10),
                    weight_unit=WEIGHT_UNIT_LB,
                    rest_seconds=60,
                ),
                CsvEntry(row=3, exercise='Triceps Pushdown', sets=3, reps=Decimal(12)),
            ],
        ],
    ),
    CsvDay(name='Rest', is_rest=True),
    CsvDay(
        name='Pull',
        slots=[[CsvEntry(row=5, exercise='Pull-ups', sets=4, reps=Decimal(6))]],
    ),
]


class RoutineCsvTestCase(SimpleTestCase):
    """
    Base class with helpers for the parser tests
    """

    def parse(self, text: str) -> list[CsvDay]:
        return parse_routine_csv(text.encode())

    def parse_row(self, **cells) -> CsvEntry:
        """Parses a file with a single, otherwise valid row"""
        return self.parse(self.file_with_row(**cells))[0].slots[0][0]

    @staticmethod
    def file_with_row(**cells) -> str:
        row = {'day': 'Push', 'exercise': 'Squats', 'sets': '3', 'reps': '8', **cells}
        values = (row.get(column, '').replace('"', '""') for column in CSV_COLUMNS)
        return HEADER + '\n' + ','.join(f'"{value}"' for value in values)

    def get_errors(self, content: str | bytes) -> list:
        if isinstance(content, str):
            content = content.encode()
        with self.assertRaises(RoutineCsvException) as context:
            parse_routine_csv(content)
        return context.exception.errors

    def assert_file_error(self, content: str | bytes, message: str):
        """The only error is one without a row"""
        errors = self.get_errors(content)
        self.assertEqual([(e.row, e.column) for e in errors], [(None, None)])
        self.assertIn(message, errors[0].message)

    def assert_row_errors(self, content: str, expected: list[tuple[int, str | None]]):
        """The errors have exactly these rows and columns"""
        self.assertEqual([(e.row, e.column) for e in self.get_errors(content)], expected)


class ParseRoutineCsvTestCase(RoutineCsvTestCase):
    """
    Tests files that can be imported
    """

    def test_complete_routine(self):
        """All values, supersets and rest days are read"""
        self.assertEqual(self.parse(ROUTINE), ROUTINE_DAYS)

    def test_file_variants(self):
        """The formats written by spreadsheet programs give the same result"""
        semicolon = ROUTINE.replace(',', ';')
        cases = {
            'semicolon': semicolon.encode(),
            'semicolon and decimal comma': semicolon.replace('.5', ',5').encode(),
            'tab': ROUTINE.replace(',', '\t').encode(),
            'byte order mark': ROUTINE.encode('utf-8-sig'),
            'windows line endings': ROUTINE.replace('\n', '\r\n').encode(),
            'old mac line endings': ROUTINE.replace('\n', '\r').encode(),
            'no final line break': ROUTINE.rstrip('\n').encode(),
            'blank rows': ROUTINE.replace('\nRest', '\n\n,,,\nRest').encode(),
            'empty rows at the end': (ROUTINE + ',,,,,,,,,,\n' * 300).encode(),
            'empty columns at the end': ROUTINE.replace('\n', ',,\n').encode(),
            'spaces around the values': ROUTINE.replace(',', ' , ').encode(),
            'upper case header': ROUTINE.replace(HEADER, HEADER.upper()).encode(),
        }
        for name, content in cases.items():
            with self.subTest(name):
                self.assertEqual(parse_routine_csv(content), ROUTINE_DAYS)

    def test_required_columns_only(self):
        """Optional columns can be left out and the order of the columns is free"""
        days = self.parse('reps,sets,exercise,day\n8,3,Squats,Legs\n')
        entry = CsvEntry(row=1, exercise='Squats', sets=3, reps=Decimal(8))
        self.assertEqual(days, [CsvDay(name='Legs', slots=[[entry]])])

    def test_short_rows(self):
        """Missing cells at the end of a row are empty"""
        days = self.parse(f'{HEADER}\nLegs,Squats,3,8\nRest\n')
        self.assertEqual(
            [(day.name, day.is_rest) for day in days], [('Legs', False), ('Rest', True)]
        )

    def test_repeated_days(self):
        """Only consecutive rows with the same day are grouped, rest days never are"""
        days = self.parse(
            'day,exercise,sets,reps\n'
            'Push,A,3,8\npush,B,3,8\nRest,,,\nRest,,,\nPush,C,3,8\nLegs,D,3,8\n'
        )
        self.assertEqual(
            [(day.name, [slot[0].exercise for slot in day.slots]) for day in days],
            [('Push', ['A', 'B']), ('Rest', []), ('Rest', []), ('Push', ['C']), ('Legs', ['D'])],
        )

    def test_supersets(self):
        """Supersets end with the value, the day or a row without one"""
        days = self.parse(
            'day,exercise,sets,reps,superset\n'
            'Push,A,3,8,1\nPush,B,3,8,1\nPush,C,3,8,2\nPush,D,3,8,2\nPush,E,3,8,\nPush,F,3,8,\n'
            'Pull,G,3,8,2\nPull,H,3,8,2\nPull,I,3,8,2\n'
        )
        self.assertEqual(
            [[[entry.exercise for entry in slot] for slot in day.slots] for day in days],
            [[['A', 'B'], ['C', 'D'], ['E'], ['F']], [['G', 'H', 'I']]],
        )

    def test_texts(self):
        """Quoted separators, quotation marks, line breaks and unicode are kept"""
        entry = self.parse_row(
            exercise='Übung  für\u00a0Beine',
            notes='Slow, "controlled"; 3-1-1\r\nThen =stop',
        )
        self.assertEqual(entry.exercise, 'Übung für Beine')
        self.assertEqual(entry.notes, 'Slow, "controlled"; 3-1-1\nThen =stop')

    def test_limits(self):
        """The highest and lowest allowed values are accepted"""
        for column, value, expected in (
            ('sets', '1', 1),
            ('sets', '50', 50),
            ('reps', '3000', Decimal(3000)),
            ('reps_max', '8', Decimal(8)),
            ('weight', '0', Decimal(0)),
            ('weight', '2999,99', Decimal('2999.99')),
            ('rir', '0', Decimal(0)),
            ('rir', '4.5', Decimal('4.5')),
            ('rest_seconds', '0', 0),
            ('rest_seconds', '1800', 1800),
            ('notes', 'a' * 100, 'a' * 100),
            ('weight_unit', 'KG', WEIGHT_UNIT_KG),
            ('weight_unit', 'lbs', WEIGHT_UNIT_LB),
        ):
            with self.subTest(column=column, value=value):
                self.assertEqual(getattr(self.parse_row(**{column: value}), column), expected)
        self.assertEqual(self.parse(self.file_with_row(day='a' * 20))[0].name, 'a' * 20)

    def test_maximum_number_of_rows(self):
        """A file with exactly the allowed number of rows can be imported"""
        days = self.parse('day,exercise,sets,reps\n' + 'A,Squats,3,8\n' * MAX_IMPORT_ENTRIES)
        self.assertEqual(len(days[0].slots), MAX_IMPORT_ENTRIES)


class RoutineCsvFileErrorTestCase(RoutineCsvTestCase):
    """
    Tests files that can't be read or don't have the right columns
    """

    def test_unreadable_files(self):
        """Empty, too large and wrongly encoded files are rejected"""
        umlaut = ROUTINE.replace('Pause', 'Übung')
        cases = {
            'no content': (b'', 'empty'),
            'only whitespace': (b'\xef\xbb\xbf \n\n', 'empty'),
            'too large': (b'a' * (MAX_IMPORT_FILE_SIZE + 1), 'larger than 1 MB'),
            'windows encoding': (umlaut.encode('cp1252'), 'CSV UTF-8'),
            'utf-16': (umlaut.encode('utf-16'), 'CSV UTF-8'),
            'utf-16 without mark': (ROUTINE.encode('utf-16-le'), 'CSV UTF-8'),
            'excel file': (b'PK\x03\x04\x14\x00\x06\x00', 'CSV UTF-8'),
        }
        for name, (content, message) in cases.items():
            with self.subTest(name):
                self.assert_file_error(content, message)

    def test_no_header(self):
        """Without the column names the file is rejected"""
        for content in ('Push,Bench Press,3,8\n', 'day|exercise|sets|reps\n', '"day,exercise\n'):
            with self.subTest(content):
                self.assert_file_error(content, 'must contain the column names')

    def test_no_rows(self):
        """A file with only a header is rejected"""
        self.assert_file_error(f'{HEADER}\n,,,\n', 'no rows')

    def test_wrong_columns(self):
        """All unknown, duplicate and missing columns are reported"""
        errors = self.get_errors('day,exercise,sets,rep_max,notes,notes\nPush,Squats,3,8,,\n')
        self.assertEqual(
            [error.message for error in errors],
            [
                'Unknown column "rep_max".',
                'Duplicate column "notes".',
                'Missing column "reps".',
            ],
        )

    def test_too_many_rows(self):
        """Reading stops after the allowed number of rows"""
        content = 'day,exercise,sets,reps\n' + 'A,Squats,3,8\n' * (MAX_IMPORT_ENTRIES + 1)
        self.assert_file_error(content, f'more than {MAX_IMPORT_ENTRIES} rows')


class RoutineCsvRowErrorTestCase(RoutineCsvTestCase):
    """
    Tests errors in the rows and their reported position
    """

    def test_invalid_values(self):
        """Values that are malformed or outside of the limits are rejected"""
        cases = {
            'day': ('', 'a' * 21),
            'exercise': ('a' * 201,),
            'sets': ('', '0', '51', '3.0', '-3', 'three', '3x', '٣', '9' * 5000),
            'reps': ('', '0', '3001', '8-12', '08. Dez', '8.12', '1e1'),
            'reps_max': ('0', '7', '3001', '8-12'),
            'weight': ('-5', '3001', '1,000', '1.234,5', '1e3', '1_000', 'NaN', 'Infinity', '60kg'),
            'weight_unit': ('stone', 'k g'),
            'rir': ('5', '1.3', '-1', 'x'),
            'rest_seconds': ('1801', '1:30', '90s', '1.5'),
            'superset': ('A',),
            'notes': ('a' * 101,),
        }
        for column, values in cases.items():
            for value in values:
                with self.subTest(column=column, value=value[:20]):
                    self.assert_row_errors(self.file_with_row(**{column: value}), [(1, column)])

    def test_all_errors_are_reported(self):
        """Every invalid cell of every row is reported, sorted by row"""
        content = (
            f'{HEADER}\n'
            'Push,A,x,y,,z,,,,1,\n'
            'Push,B,3,8,,,,,,,\n'
            ',C,3,8,,,stone,,,,\n'
            'Push,D,3,8,,,,,,1,\n'
        )
        self.assert_row_errors(
            content,
            [
                (1, 'sets'),
                (1, 'reps'),
                (1, 'weight'),
                (1, 'superset'),
                (3, 'day'),
                (3, 'weight_unit'),
                (4, 'superset'),
            ],
        )

    def test_position(self):
        """Rows are counted without blank ones, lines as they are in the file"""
        content = (
            'day,exercise,sets,reps,notes\n'
            '\n'
            'A,Squats,3,oops,"Top set, then\nback-off"\n'
            ',,,,\n'
            'B,Row,3,8,"Keep\nROM"\n'
            'C,Row,3,oops,\n'
        )
        self.assertEqual(
            [(e.row, e.line_start, e.line_end, e.column) for e in self.get_errors(content)],
            [(1, 3, 4, 'reps'), (3, 8, 8, 'reps')],
        )

    def test_rest_day_with_values(self):
        """A row with values but without an exercise is not taken for a rest day"""
        self.assert_row_errors(f'{HEADER}\nPush,,3,8\n', [(1, 'exercise')])
        self.assert_row_errors(f'{HEADER}\nRest,,,,,,,,,,Sleep\n', [(1, 'exercise')])

    def test_rest_day_named_like_training_day(self):
        """A missing exercise within a training day is not taken for a rest day"""
        header = 'day,exercise,sets,reps\n'
        cases = {
            'between': ('Push,A,3,8\nPush,,,\nPush,B,3,8\n', [2]),
            'before': ('push,,,\nPush,A,3,8\n', [1]),
            'after': ('Push,A,3,8\nPush,,,\n', [2]),
            'with other values': ('Push,A,3,8\nPush,,3,8\n', [2]),
        }
        for name, (rows, expected) in cases.items():
            with self.subTest(name):
                self.assert_row_errors(header + rows, [(row, 'exercise') for row in expected])

    def test_messages(self):
        """The messages for common mistakes explain how to fix them"""
        cases = (
            ('reps', '8-12', 'use reps and reps_max'),
            ('reps_max', '8-12', 'use reps and reps_max'),
            ('sets', '3x', 'Enter a whole number.'),
            ('rest_seconds', '2 min', 'whole seconds'),
            ('rir', '1-2', 'from 0 to 4.5 in steps of 0.5'),
            ('rir', '5', 'from 0 to 4.5 in steps of 0.5'),
            ('weight', '60kg', 'without a unit'),
            ('superset', 'A1', 'A and A instead of A1 and A2'),
        )
        for column, value, message in cases:
            with self.subTest(column=column, value=value):
                errors = self.get_errors(self.file_with_row(**{column: value}))
                self.assertEqual(len(errors), 1)
                self.assertIn(message, errors[0].message)

    def test_too_many_cells(self):
        """An unquoted separator is reported and doesn't cause follow-up errors"""
        content = f'{HEADER}\nPush,A,3,8,,,,,,1,Slow, controlled\nPush,B,3,8,,,,,,1,\n'
        self.assert_row_errors(content, [(1, None)])

    def test_value_below_empty_header(self):
        """A value in a column without a name is reported"""
        self.assert_row_errors('day,exercise,,sets,reps\nPush,Squats,x,3,8\n', [(1, None)])

    def test_broken_quotation_marks(self):
        """Reading stops at the broken row, errors before it are still reported"""
        for name, notes in {'not closed': '"Slow', 'text after': '"Slow"ly'}.items():
            with self.subTest(name):
                errors = self.get_errors(
                    'day,exercise,sets,reps,superset,notes\n'
                    'Push,A,x,8,1,\n'
                    f'Push,B,3,8,1,{notes}\n'
                    'Push,C,3,8,,\n'
                )
                self.assertEqual([(e.row, e.line_start) for e in errors], [(1, 2), (None, 3)])
                self.assertIn('quotation marks', errors[1].message)
