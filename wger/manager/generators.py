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
from django.utils import timezone
from django.utils.timezone import make_aware

# wger
from wger.exercises.models import Exercise
from wger.gym.helpers import get_user_last_activity
from wger.manager.consts import RIR_OPTIONS
from wger.manager.helpers import reset_routine_cache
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
from wger.trophies.services.statistics import UserStatisticsService
from wger.trophies.signals import _trigger_trophy_evaluation


def generate_routines(user: User, nr_routines: int, exercises: list | None = None) -> list:
    """
    Creates routines with random days, exercises and set configs for a user

    The routines follow each other without overlap: the first one is the current one,
    started up to six weeks ago, each further one ends the day before the previous starts.
    Pass the exercises when calling this for many users, to load them only once.
    The parts below the routine are bulk-created without save signals: they are new,
    so there is no cache to reset.
    """
    if exercises is None:
        exercises = list(Exercise.objects.all())
    repetition_rounding = user.userprofile.repetitions_rounding

    routines = []
    days = []
    duration = datetime.timedelta(weeks=6)
    start_date = datetime.date.today() - datetime.timedelta(days=random.randint(0, 41))
    for _ in range(nr_routines):
        uid = str(uuid.uuid4()).split('-')

        routine = Routine(
            user=user,
            name=f'Dummy routine - {uid[0]}',
            start=start_date,
            end=start_date + duration,
            fit_in_week=True,
        )
        routine.save()
        routines.append(routine)
        start_date -= duration + datetime.timedelta(days=1)

        for i in range(random.randint(2, 5)):
            uid = str(uuid.uuid4()).split('-')
            days.append(Day(routine=routine, name=f'Dummy day - {uid[0]}', order=i))
    Day.objects.bulk_create(days)

    slots = []
    slot_exercises = []
    for day in days:
        for order, exercise in enumerate(random.choices(exercises, k=random.randint(3, 6)), 1):
            slots.append(Slot(day=day, order=order))
            slot_exercises.append(exercise)
    Slot.objects.bulk_create(slots)

    slot_entries = SlotEntry.objects.bulk_create(
        SlotEntry(
            exercise=exercise,
            order=slot.order + 1,
            slot=slot,
            repetition_rounding=repetition_rounding,
            weight_rounding=2.5,
        )
        for slot, exercise in zip(slots, slot_exercises)
    )

    configs = {}
    for slot_entry in slot_entries:
        for config in _random_configs(slot_entry):
            configs.setdefault(type(config), []).append(config)
    for config_class, objects in configs.items():
        config_class.objects.bulk_create(objects)

    return routines


def _random_configs(slot_entry: SlotEntry) -> list:
    """
    Returns random set, repetition, weight, RiR and rest configs for a slot entry
    """
    reps = random.choice([1, 3, 5, 8, 10, 12, 15])
    sets = random.randint(2, 4)
    weight = random.randint(20, 100)
    rest = random.choice(range(100, 201, 10))
    rir = random.choice(RIR_OPTIONS)

    configs = []

    def add(config_class, value):
        configs.append(
            config_class(
                slot_entry=slot_entry,
                value=value,
                iteration=1,
                operation=OperationChoices.REPLACE,
            )
        )

    if random.random() < 0.9:
        add(SetsConfig, sets)
        if random.random() < 0.3:
            add(MaxSetsConfig, sets + random.randint(1, 3))

    if random.random() < 0.8:
        add(RepetitionsConfig, reps)
        if random.random() < 0.3:
            add(MaxRepetitionsConfig, reps + random.randint(1, 3))

    if random.random() < 0.8:
        add(WeightConfig, weight)
        if random.random() < 0.3:
            add(MaxWeightConfig, weight + random.randint(1, 5))

    if random.random() < 0.3 and rir:
        add(RiRConfig, rir)

    if random.random() < 0.3:
        add(RestConfig, rest)

    return configs


def generate_workout_diary(user: User, weeks: int | None = None) -> list:
    """
    Creates sessions and logs for every planned set of the user's routines up to today

    With weeks, only the days of the last weeks are logged.

    The logged values vary randomly around the planned ones. Sessions and logs are
    bulk-created, the work of their save signals (caches, statistics, trophies) is
    done once at the end.
    """
    today = timezone.localdate(timezone=user.userprofile.zone_info)
    first_day = today - datetime.timedelta(weeks=weeks) if weeks else datetime.date.min
    routines = list(Routine.objects.filter(user=user))
    new_sessions = []
    logs = []
    for routine in routines:
        if routine.end < first_day or routine.start > today:
            continue
        sessions = {
            timezone.localtime(s.datetime_start).date(): s
            for s in WorkoutSession.objects.filter(user=user, routine=routine)
        }

        for day_data in routine.date_sequence:
            if day_data.day is None or not first_day <= day_data.date <= today:
                continue
            aware_date = make_aware(datetime.datetime.combine(day_data.date, datetime.time()))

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

                        session = sessions.get(day_data.date)
                        if not session:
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
                            session = WorkoutSession(
                                user=user,
                                routine=routine,
                                datetime_start=datetime_start,
                                datetime_end=datetime_start
                                + datetime.timedelta(
                                    hours=random.randint(1, 3),
                                    minutes=random.randint(0, 59),
                                    seconds=random.randint(0, 59),
                                ),
                                impression=random.choice(
                                    [
                                        WorkoutSession.IMPRESSION_GOOD,
                                        WorkoutSession.IMPRESSION_BAD,
                                        WorkoutSession.IMPRESSION_NEUTRAL,
                                    ]
                                ),
                            )
                            sessions[day_data.date] = session
                            new_sessions.append(session)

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

    WorkoutSession.objects.bulk_create(new_sessions)
    logs = WorkoutLog.objects.bulk_create(logs)

    for routine in routines:
        reset_routine_cache(routine, structure=False)
    user.usercache.last_activity = get_user_last_activity(user)
    user.usercache.save()
    UserStatisticsService.update_statistics(user)
    _trigger_trophy_evaluation(user.id)

    return logs
