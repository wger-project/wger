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
import random
import uuid

# Django
from django.contrib.auth.models import User
from django.utils.timezone import make_aware

# wger
from wger.exercises.models import Exercise
from wger.manager.consts import RIR_OPTIONS
from wger.manager.models import (
    Day,
    MaxRepetitionsConfig,
    MaxSetsConfig,
    MaxWeightConfig,
    RepetitionsConfig,
    RestConfig,
    RiRConfig,
    Routine,
    SetsConfig,
    Slot,
    SlotEntry,
    WeightConfig,
    WorkoutLog,
    WorkoutSession,
)
from wger.manager.models.abstract_config import OperationChoices


def generate_routines(user: User, nr_routines: int, exercises: list | None = None) -> list:
    """
    Creates routines with random days, exercises and set configs for a user

    Pass the exercises when calling this for many users, to load them only once.
    """
    if exercises is None:
        exercises = list(Exercise.objects.all())

    routines = []
    for _ in range(nr_routines):
        uid = str(uuid.uuid4()).split('-')
        start_date = datetime.date.today() - datetime.timedelta(days=random.randint(0, 100))

        routine = Routine(
            user=user,
            name=f'Dummy routine - {uid[0]}',
            start=start_date,
            end=start_date + datetime.timedelta(weeks=6),
            fit_in_week=True,
        )
        routine.save()
        routines.append(routine)

        day_list = []
        for i in range(random.randint(2, 5)):
            uid = str(uuid.uuid4()).split('-')
            day = Day(routine=routine, name=f'Dummy day - {uid[0]}', order=i)
            day.save()
            day_list.append(day)

        for day in day_list:
            order = 1
            for exercise in random.choices(exercises, k=random.randint(3, 6)):
                slot = Slot(day=day, order=order)
                slot.save()
                order += 1

                slot_entry = SlotEntry(
                    exercise=exercise,
                    order=order,
                    slot=slot,
                    weight_rounding=2.5,
                )
                slot_entry.save()
                _generate_configs(slot_entry)

    return routines


def _generate_configs(slot_entry: SlotEntry):
    """
    Adds random set, repetition, weight, RiR and rest configs to a slot entry
    """
    reps = random.choice([1, 3, 5, 8, 10, 12, 15])
    sets = random.randint(2, 4)
    weight = random.randint(20, 100)
    rest = random.choice(range(100, 201, 10))
    rir = random.choice(RIR_OPTIONS)

    def save_config(config_class, value):
        config_class(
            slot_entry=slot_entry,
            value=value,
            iteration=1,
            operation=OperationChoices.REPLACE,
        ).save()

    if random.random() < 0.9:
        save_config(SetsConfig, sets)
        if random.random() < 0.3:
            save_config(MaxSetsConfig, sets + random.randint(1, 3))

    if random.random() < 0.8:
        save_config(RepetitionsConfig, reps)
        if random.random() < 0.3:
            save_config(MaxRepetitionsConfig, reps + random.randint(1, 3))

    if random.random() < 0.8:
        save_config(WeightConfig, weight)
        if random.random() < 0.3:
            save_config(MaxWeightConfig, weight + random.randint(1, 5))

    if random.random() < 0.3 and rir:
        save_config(RiRConfig, rir)

    if random.random() < 0.3:
        save_config(RestConfig, rest)


def generate_workout_diary(user: User) -> list:
    """
    Creates sessions and logs for every planned set of the user's routines

    The logged values vary randomly around the planned ones.
    """
    logs = []
    for routine in Routine.objects.filter(user=user):
        for day_data in routine.date_sequence:
            aware_date = make_aware(datetime.datetime.combine(day_data.date, datetime.time()))
            if day_data.day is None:
                continue

            for slot_data in day_data.day.get_slots_gym_mode(day_data.iteration):
                for exercise_id in slot_data.exercises:
                    for set_data in slot_data.sets:
                        repetitions = (
                            set_data.repetitions + random.randint(-1, 2)
                            if set_data.repetitions
                            else random.randint(3, 12)
                        )
                        weight = (
                            set_data.weight + random.randint(-4, 10)
                            if set_data.weight
                            else random.randint(30, 50)
                        )
                        rir = (
                            set_data.rir + random.randint(0, 1)
                            if set_data.rir
                            else random.choice(RIR_OPTIONS)
                        )
                        rest = (
                            set_data.rest + random.randint(-10, 40)
                            if set_data.rest
                            else random.randint(120, 180)
                        )

                        datetime_start = make_aware(
                            datetime.datetime.combine(
                                day_data.date,
                                datetime.time(
                                    random.randint(8, 20),
                                    random.randint(0, 59),
                                    random.randint(0, 59),
                                ),
                            )
                        )
                        datetime_end = datetime_start + datetime.timedelta(
                            hours=random.randint(1, 3),
                            minutes=random.randint(0, 59),
                            seconds=random.randint(0, 59),
                        )

                        session = WorkoutSession.objects.filter(
                            user=user,
                            routine=routine,
                            datetime_start__date=day_data.date,
                        ).first()

                        if not session:
                            session = WorkoutSession.objects.create(
                                user=user,
                                routine=routine,
                                datetime_start=datetime_start,
                                datetime_end=datetime_end,
                                impression=random.choice(
                                    [
                                        WorkoutSession.IMPRESSION_GOOD,
                                        WorkoutSession.IMPRESSION_BAD,
                                        WorkoutSession.IMPRESSION_NEUTRAL,
                                    ]
                                ),
                            )

                        logs.append(
                            WorkoutLog(
                                slot_entry_id=set_data.slot_entry_id,
                                iteration=day_data.iteration,
                                user=user,
                                session=session,
                                exercise_id=exercise_id,
                                routine=routine,
                                repetitions=repetitions,
                                repetitions_target=set_data.repetitions,
                                repetitions_unit_id=set_data.repetitions_unit,
                                weight=weight,
                                weight_target=set_data.weight,
                                weight_unit_id=set_data.weight_unit,
                                date=aware_date,
                                rir=rir,
                                rir_target=set_data.rir,
                                rest=rest,
                                rest_target=set_data.rest,
                            )
                        )

    return WorkoutLog.objects.bulk_create(logs)
