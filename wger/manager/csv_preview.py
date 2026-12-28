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
Matches the exercises of a parsed CSV file and prepares the data for the preview
"""

# Standard Library
from collections import defaultdict
from dataclasses import dataclass

# wger
from wger.exercises.api.filtersets import ExerciseFilterSet
from wger.exercises.models import (
    Alias,
    Exercise,
    Translation,
)
from wger.manager.consts import REP_UNIT_REPETITIONS
from wger.manager.csv_import import (
    WEIGHT_UNITS,
    CsvDay,
    CsvEntry,
)
from wger.utils.constants import ENGLISH_SHORT_NAME
from wger.utils.language import load_language


MAX_SUGGESTIONS = 5


@dataclass
class ExerciseMatch:
    """
    The exercise found for a name

    Without a clear match there is no exercise, only suggestions. The name is then the
    one from the file, otherwise the one of the exercise.
    """

    name: str
    exercise: int | None = None
    suggestions: list[dict] | None = None


def get_display_name(names: dict[str, str]) -> str:
    """The name in the user's language from names by language code, otherwise in English"""
    for language in (load_language().short_name, ENGLISH_SHORT_NAME):
        if language in names:
            return names[language]
    return next(iter(names.values()), '')


def match_exercises(names: list[str]) -> dict[str, ExerciseMatch]:
    """
    Find the exercises with exactly these names, ignoring the case

    Names in the user's language and in English come first, then the ones in other
    languages, then aliases. The result uses the casefolded names as keys.
    """
    languages = {load_language().short_name, ENGLISH_SHORT_NAME}
    names_by_exercise = defaultdict(dict)
    preferred, other, aliases = defaultdict(set), defaultdict(set), defaultdict(set)

    # All names at once, comparing in python also ignores the case of umlauts on SQLite
    for name, exercise_id, language in Translation.objects.order_by('id').values_list(
        'name', 'exercise_id', 'language__short_name'
    ):
        names_by_exercise[exercise_id][language] = name
        (preferred if language in languages else other)[_normalize(name)].add(exercise_id)
    for alias, exercise_id in Alias.objects.values_list('alias', 'translation__exercise_id'):
        aliases[_normalize(alias)].add(exercise_id)

    matches = {}
    for name in names:
        key = _normalize(name)
        if key in matches:
            continue

        found = preferred.get(key) or other.get(key) or aliases.get(key) or set()
        if len(found) == 1:
            exercise_id = next(iter(found))
            matches[key] = ExerciseMatch(
                get_display_name(names_by_exercise[exercise_id]), exercise_id
            )
        else:
            exercise_ids = sorted(found)[:MAX_SUGGESTIONS] or _search(name, languages)
            matches[key] = ExerciseMatch(
                name,
                suggestions=[
                    {'id': pk, 'name': get_display_name(names_by_exercise[pk])}
                    for pk in exercise_ids
                ],
            )
    return matches


def build_preview(days: list[CsvDay], weight_unit: str) -> dict:
    """
    The data for RoutineImportPreviewSerializer

    The weight unit is used for all exercises without one.
    """
    matches = match_exercises(
        [entry.exercise for day in days for slot in day.slots for entry in slot]
    )

    return {
        'days': [
            {
                'name': day.name,
                'is_rest': day.is_rest,
                'slots': [
                    {
                        'entries': [
                            _build_entry(entry, matches[_normalize(entry.exercise)], weight_unit)
                            for entry in slot
                        ]
                    }
                    for slot in day.slots
                ],
            }
            for day in days
        ],
        'unmatched': [match for match in matches.values() if match.exercise is None],
    }


def _build_entry(entry: CsvEntry, match: ExerciseMatch, weight_unit: str) -> dict:
    def config(value) -> list[dict]:
        return [] if value is None else [{'iteration': 1, 'value': value}]

    return {
        'exercise': match.exercise,
        'exercise_name': match.name,
        'comment': entry.notes,
        'repetition_unit': REP_UNIT_REPETITIONS,
        'weight_unit': entry.weight_unit or WEIGHT_UNITS[weight_unit],
        'setsconfig_set': config(entry.sets),
        'repetitionsconfig_set': config(entry.reps),
        'maxrepetitionsconfig_set': config(entry.reps_max),
        'weightconfig_set': config(entry.weight),
        'rirconfig_set': config(entry.rir),
        'restconfig_set': config(entry.rest_seconds),
    }


def _normalize(name: str) -> str:
    return ' '.join(name.split()).casefold()


def _search(name: str, languages: set[str]) -> list[int]:
    """The best results of the regular exercise search"""
    filterset = ExerciseFilterSet(
        data={'name__search': name, 'language__code': ','.join(languages)},
        queryset=Exercise.objects.all(),
    )
    return [exercise.pk for exercise in filterset.qs[:MAX_SUGGESTIONS]]
