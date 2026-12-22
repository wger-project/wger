#  This file is part of wger Workout Manager <https://github.com/wger-project>.
#  Copyright (C) 2013 - 2021 wger Team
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

# Django
from django.db import models

# wger
from wger.manager.dataclasses import SlotData


class DayType(models.TextChoices):
    CUSTOM = 'custom'
    ENOM = 'enom'
    AMRAP = 'amrap'
    HIIT = 'hiit'
    TABATA = 'tabata'
    EDT = 'edt'
    RFT = 'rft'
    AFAP = 'afap'


class DayRecurrence(models.TextChoices):
    """How a day is placed on the calendar (issue #2376)."""

    SEQUENTIAL = 'sequential', 'Sequential'
    WEEKLY = 'weekly', 'Weekly'
    DAILY = 'daily', 'Daily'


class Day(models.Model):
    """
    Model for a training day
    """

    class Meta:
        ordering = [
            'order',
        ]

    routine = models.ForeignKey(
        'Routine',
        verbose_name='Routine',
        on_delete=models.CASCADE,
        related_name='days',
    )

    order = models.PositiveIntegerField(
        default=1,
        null=False,
        verbose_name='Order',
        db_index=True,
    )

    type = models.CharField(
        choices=DayType.choices,
        max_length=10,
        default=DayType.CUSTOM,
        null=False,
    )

    name = models.CharField(
        max_length=20,
        verbose_name='Name',
        blank=True,  # needed for rest days
    )

    description = models.CharField(
        max_length=1000,
        verbose_name='Description',
        blank=True,
    )

    is_rest = models.BooleanField(
        default=False,
    )
    """
    Flag indicating that this day is a rest day.

    Rest days have no exercises
    """

    need_logs_to_advance = models.BooleanField(
        default=False,
    )
    """
    Needs logs to advance to the next day
    """

    recurrence = models.CharField(
        choices=DayRecurrence.choices,
        max_length=12,
        default=DayRecurrence.SEQUENTIAL,
        null=False,
        help_text=(
            'sequential: cycle through days in order (default). '
            'weekly: repeat on weekday. daily: repeat every day.'
        ),
    )
    """How this day is scheduled on the calendar"""

    weekday = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text='0=Monday … 6=Sunday. Required when recurrence is weekly.',
    )
    """Python ``date.weekday()`` value for weekly recurrence"""

    config = models.JSONField(
        default=None,
        null=True,
    )
    """JSON configuration field for custom behaviour"""

    def __str__(self):
        """
        Return a more human-readable representation
        """
        return self.description

    def matches_date(self, date) -> bool:
        """Whether this day should appear on the given calendar date."""
        if self.recurrence == DayRecurrence.DAILY:
            return True
        if self.recurrence == DayRecurrence.WEEKLY:
            return self.weekday is not None and date.weekday() == self.weekday
        return False

    def save(self, *args, **kwargs):
        # Rest days have no exercises
        if self.pk and self.is_rest:
            for slot in self.slots.all():
                slot.delete()

        if self.recurrence != DayRecurrence.WEEKLY:
            self.weekday = None

        return super().save(*args, **kwargs)

    def get_owner_object(self):
        """
        Returns the object that has owner information
        """
        return self.routine

    def get_slots_gym_mode(self, iteration: int, with_history: bool = True) -> list[SlotData]:
        """
        Return the sets for this day
        """
        slots = getattr(self, 'prefetched_slots', self.slots.all())

        return [
            SlotData(comment=s.comment, sets=s.set_data_gym(iteration, with_history)) for s in slots
        ]

    def get_slots_display_mode(self, iteration: int, with_history: bool = True) -> list[SlotData]:
        """
        Return the sets for this day.

        The difference to get_slots above is that here some data massaging happens
        so that we can better display the data in the template. Specially, we
        collect the sets for the same exercise in the same slot.

        This only happens for slots that have only one exercise.

        Instead of
        * Slot1 -> Exercise1, [Config1]
        * Slot2 -> Exercise1, [Config2]
        * Slot3 -> Exercise1, [Config3]

        We return
        * Slot1 -> Exercise1, [Config1, Config2, Config3]

        """
        out = []
        last_exercise_id = None
        current_slot = None

        slots = getattr(self, 'prefetched_slots', self.slots.all())

        for slot in slots:
            slot_data = SlotData(
                comment=slot.comment,
                sets=[s.data for s in slot.set_data(iteration, with_history)],
            )
            exercises = slot_data.exercises

            # slot is superset
            if len(exercises) > 1:
                out.append(slot_data)
                current_slot = None

            # empty slot
            elif not exercises:
                continue

            # one exercise
            else:
                exercise_id = exercises[0]
                if current_slot is None or exercise_id != last_exercise_id:
                    current_slot = slot_data
                    out.append(slot_data)
                    last_exercise_id = exercise_id
                else:
                    current_slot.sets.extend(slot_data.sets)

        return out
