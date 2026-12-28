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
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

# Third Party
from rest_framework import serializers

# wger
from wger.manager.api.consts import BASE_CONFIG_FIELDS
from wger.manager.api.fields import DecimalOrIntegerField
from wger.manager.api.validators import validate_requirements
from wger.manager.consts import MAX_IMPORT_ENTRIES
from wger.manager.models import (
    Day,
    MaxRepetitionsConfig,
    MaxRestConfig,
    MaxRiRConfig,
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
from wger.manager.models.abstract_config import StepChoices


class RoutineSerializer(serializers.ModelSerializer):
    """
    Routine serializer
    """

    class Meta:
        model = Routine
        fields = (
            'id',
            'name',
            'description',
            'created',
            'start',
            'end',
            'fit_in_week',
            'is_template',
            'is_public',
        )

    def validate(self, data):
        start = data.get('start') or getattr(self.instance, 'start', None)
        end = data.get('end') or getattr(self.instance, 'end', None)
        if start and end:
            if start > end:
                raise serializers.ValidationError(
                    {'end': 'The end date cannot be before the start date.'}
                )

            if (end - start).days > Routine.MAX_DURATION_DAYS:
                raise serializers.ValidationError(
                    {'end': f'A routine cannot span more than {Routine.MAX_DURATION_DAYS} days.'}
                )
        return data


class DaySerializer(serializers.ModelSerializer):
    """
    Day serializer
    """

    class Meta:
        model = Day
        fields = (
            'id',
            'routine',
            'order',
            'name',
            'description',
            'is_rest',
            'need_logs_to_advance',
            'type',
            'config',
        )


class BaseConfigSerializer(serializers.ModelSerializer):
    """
    Base Config serializer
    """

    requirements = serializers.JSONField(
        validators=[validate_requirements],
        allow_null=True,
        required=False,
    )


class WeightConfigSerializer(BaseConfigSerializer):
    """
    Weight Config serializer
    """

    class Meta:
        model = WeightConfig
        fields = BASE_CONFIG_FIELDS


class MaxWeightConfigSerializer(BaseConfigSerializer):
    """
    Max Weight Config serializer
    """

    class Meta:
        model = MaxWeightConfig
        fields = BASE_CONFIG_FIELDS


class RepetitionsConfigSerializer(BaseConfigSerializer):
    """
    Repetition Config serializer
    """

    class Meta:
        model = RepetitionsConfig
        fields = BASE_CONFIG_FIELDS


class MaxRepetitionsConfigSerializer(BaseConfigSerializer):
    """
    Max Repetition Config serializer
    """

    class Meta:
        model = MaxRepetitionsConfig
        fields = BASE_CONFIG_FIELDS


class SetNrConfigSerializer(BaseConfigSerializer):
    """
    Set Nr config serializer
    """

    class Meta:
        model = SetsConfig
        fields = BASE_CONFIG_FIELDS


class MaxSetNrConfigSerializer(BaseConfigSerializer):
    """
    Max Set Nr config serializer
    """

    class Meta:
        model = MaxSetsConfig
        fields = BASE_CONFIG_FIELDS


class RiRConfigSerializer(BaseConfigSerializer):
    """
    RiR Config serializer
    """

    class Meta:
        model = RiRConfig
        fields = BASE_CONFIG_FIELDS


class MaxRiRConfigSerializer(BaseConfigSerializer):
    """
    RiR Config serializer
    """

    class Meta:
        model = MaxRiRConfig
        fields = BASE_CONFIG_FIELDS


class RestConfigSerializer(BaseConfigSerializer):
    """
    Rest Config serializer
    """

    class Meta:
        model = RestConfig
        fields = BASE_CONFIG_FIELDS


class MaxRestConfigSerializer(BaseConfigSerializer):
    """
    Rest Config serializer
    """

    class Meta:
        model = MaxRestConfig
        fields = BASE_CONFIG_FIELDS


class SlotEntryStructureSerializer(serializers.ModelSerializer):
    """
    Slot entry
    """

    weight_configs = WeightConfigSerializer(source='weightconfig_set', many=True)
    max_weight_configs = WeightConfigSerializer(source='maxweightconfig_set', many=True)
    repetitions_configs = RepetitionsConfigSerializer(source='repetitionsconfig_set', many=True)
    max_repetitions_configs = RepetitionsConfigSerializer(
        source='maxrepetitionsconfig_set', many=True
    )
    set_nr_configs = SetNrConfigSerializer(source='setsconfig_set', many=True)
    max_set_nr_configs = MaxSetNrConfigSerializer(source='maxsetsconfig_set', many=True)
    rir_configs = RiRConfigSerializer(source='rirconfig_set', many=True)
    max_rir_configs = MaxRiRConfigSerializer(source='maxrirconfig_set', many=True)
    rest_configs = RestConfigSerializer(source='restconfig_set', many=True)
    max_rest_configs = RestConfigSerializer(source='maxrestconfig_set', many=True)

    class Meta:
        model = SlotEntry
        fields = (
            'id',
            'slot',
            'exercise',
            'order',
            'comment',
            'type',
            'class_name',
            'config',
            'repetition_unit',
            'repetition_rounding',
            'repetitions_configs',
            'max_repetitions_configs',
            'weight_unit',
            'weight_rounding',
            'weight_configs',
            'max_weight_configs',
            'set_nr_configs',
            'max_set_nr_configs',
            'rir_configs',
            'max_rir_configs',
            'rest_configs',
            'max_rest_configs',
        )


class SlotStructureSerializer(serializers.ModelSerializer):
    """
    Slot
    """

    entries = SlotEntryStructureSerializer(many=True)

    class Meta:
        model = Slot
        fields = (
            'id',
            'day',
            'order',
            'comment',
            'entries',
            'config',
        )


class SlotSerializer(serializers.ModelSerializer):
    """
    Slot
    """

    class Meta:
        model = Slot
        fields = (
            'id',
            'day',
            'order',
            'comment',
            'config',
        )


class DayStructureSerializer(serializers.ModelSerializer):
    """
    Day serializer
    """

    slots = SlotStructureSerializer(many=True)

    class Meta:
        model = Day
        fields = (
            'id',
            'routine',
            'order',
            'name',
            'description',
            'is_rest',
            'need_logs_to_advance',
            'type',
            'config',
            'slots',
        )


class RoutineStructureSerializer(serializers.ModelSerializer):
    """
    Routine structure serializer
    """

    days = DayStructureSerializer(many=True)

    class Meta:
        model = Routine
        fields = (
            'id',
            'name',
            'description',
            'created',
            'start',
            'end',
            'fit_in_week',
            'days',
        )


class BaseConfigImportSerializer(serializers.ModelSerializer):
    """
    Starting value of a config, for use inside a routine import

    Progression rules can't be imported, so only the first iteration is accepted.
    """

    iteration = serializers.IntegerField(min_value=1, max_value=1, default=1)

    class Meta:
        fields = ('iteration', 'value')


class SetsConfigImportSerializer(BaseConfigImportSerializer):
    """
    Number of sets, for use inside a routine import
    """

    class Meta(BaseConfigImportSerializer.Meta):
        model = SetsConfig


class RepetitionsConfigImportSerializer(BaseConfigImportSerializer):
    """
    Repetitions, for use inside a routine import
    """

    class Meta(BaseConfigImportSerializer.Meta):
        model = RepetitionsConfig


class MaxRepetitionsConfigImportSerializer(BaseConfigImportSerializer):
    """
    Upper limit of the repetitions, for use inside a routine import
    """

    class Meta(BaseConfigImportSerializer.Meta):
        model = MaxRepetitionsConfig


class WeightConfigImportSerializer(BaseConfigImportSerializer):
    """
    Weight, for use inside a routine import
    """

    class Meta(BaseConfigImportSerializer.Meta):
        model = WeightConfig


class RiRConfigImportSerializer(BaseConfigImportSerializer):
    """
    RiR, for use inside a routine import
    """

    class Meta(BaseConfigImportSerializer.Meta):
        model = RiRConfig


class RestConfigImportSerializer(BaseConfigImportSerializer):
    """
    Rest time, for use inside a routine import
    """

    class Meta(BaseConfigImportSerializer.Meta):
        model = RestConfig


class SlotEntryImportSerializer(serializers.ModelSerializer):
    """
    Slot entry, for use inside a routine import

    Uses the field names of SlotEntryStructureSerializer.
    """

    set_nr_configs = SetsConfigImportSerializer(
        source='setsconfig_set', many=True, min_length=1, max_length=1
    )
    repetitions_configs = RepetitionsConfigImportSerializer(
        source='repetitionsconfig_set', many=True, required=False, max_length=1
    )
    max_repetitions_configs = MaxRepetitionsConfigImportSerializer(
        source='maxrepetitionsconfig_set', many=True, required=False, max_length=1
    )
    weight_configs = WeightConfigImportSerializer(
        source='weightconfig_set', many=True, required=False, max_length=1
    )
    rir_configs = RiRConfigImportSerializer(
        source='rirconfig_set', many=True, required=False, max_length=1
    )
    rest_configs = RestConfigImportSerializer(
        source='restconfig_set', many=True, required=False, max_length=1
    )

    # Not supported. Reject values instead of silently dropping them
    max_set_nr_configs = serializers.ListField(required=False, max_length=0)
    max_weight_configs = serializers.ListField(required=False, max_length=0)
    max_rir_configs = serializers.ListField(required=False, max_length=0)
    max_rest_configs = serializers.ListField(required=False, max_length=0)

    class Meta:
        model = SlotEntry
        fields = (
            'exercise',
            'comment',
            'type',
            'repetition_unit',
            'weight_unit',
            'set_nr_configs',
            'max_set_nr_configs',
            'repetitions_configs',
            'max_repetitions_configs',
            'weight_configs',
            'max_weight_configs',
            'rir_configs',
            'max_rir_configs',
            'rest_configs',
            'max_rest_configs',
        )


class SlotImportSerializer(serializers.ModelSerializer):
    """
    Slot, for use inside a routine import. More than one entry makes it a superset.
    """

    entries = SlotEntryImportSerializer(many=True, min_length=1, max_length=MAX_IMPORT_ENTRIES)

    class Meta:
        model = Slot
        fields = (
            'comment',
            'entries',
        )


class DayImportSerializer(serializers.ModelSerializer):
    """
    Day, for use inside a routine import
    """

    slots = SlotImportSerializer(many=True, required=False, max_length=MAX_IMPORT_ENTRIES)

    class Meta:
        model = Day
        fields = (
            'name',
            'description',
            'is_rest',
            'need_logs_to_advance',
            'type',
            'slots',
        )

    def validate(self, data):
        if data.get('is_rest') and data.get('slots'):
            raise serializers.ValidationError({'slots': 'A rest day cannot have exercises.'})
        return data


class RoutineImportSerializer(RoutineSerializer):
    """
    Creates a routine with all its days, slots, entries and configs

    The order of the days, slots and entries is their position in the lists.
    """

    CONFIG_MODELS = {
        'setsconfig_set': SetsConfig,
        'repetitionsconfig_set': RepetitionsConfig,
        'maxrepetitionsconfig_set': MaxRepetitionsConfig,
        'weightconfig_set': WeightConfig,
        'rirconfig_set': RiRConfig,
        'restconfig_set': RestConfig,
    }

    days = DayImportSerializer(many=True, min_length=1, max_length=MAX_IMPORT_ENTRIES)

    class Meta:
        model = Routine
        fields = (
            'name',
            'description',
            'start',
            'end',
            'fit_in_week',
            'days',
        )

    def validate(self, data):
        data = super().validate(data)

        nr_entries = sum(
            len(slot['entries']) for day in data['days'] for slot in day.get('slots', [])
        )
        if nr_entries > MAX_IMPORT_ENTRIES:
            raise serializers.ValidationError(
                {'days': f'A routine cannot have more than {MAX_IMPORT_ENTRIES} exercises.'}
            )
        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        The parts below the routine are bulk-created without save signals: each of them
        would walk the whole routine to reset caches that a new routine doesn't have. The
        defaults set in the save() methods have to be applied here.
        """
        days_data = validated_data.pop('days')
        routine = Routine.objects.create(**validated_data)
        profile = routine.user.userprofile

        days = []
        slots = []
        entries = []
        configs = {model: [] for model in self.CONFIG_MODELS.values()}

        for day_order, day_data in enumerate(days_data, 1):
            slots_data = day_data.pop('slots', [])
            day = Day(routine=routine, order=day_order, **day_data)
            days.append(day)

            for slot_order, slot_data in enumerate(slots_data, 1):
                entries_data = slot_data.pop('entries')
                slot = Slot(day=day, order=slot_order, **slot_data)
                slots.append(slot)

                for entry_order, entry_data in enumerate(entries_data, 1):
                    configs_data = {name: entry_data.pop(name, []) for name in self.CONFIG_MODELS}
                    for name in (
                        'max_set_nr_configs',
                        'max_weight_configs',
                        'max_rir_configs',
                        'max_rest_configs',
                    ):
                        entry_data.pop(name, None)

                    entry = SlotEntry(
                        slot=slot,
                        order=entry_order,
                        repetition_rounding=profile.repetitions_rounding,
                        weight_rounding=profile.weight_rounding,
                        **entry_data,
                    )
                    entries.append(entry)

                    for name, model in self.CONFIG_MODELS.items():
                        configs[model].extend(
                            model(slot_entry=entry, step=StepChoices.NOT_APPLICABLE, **config)
                            for config in configs_data[name]
                        )

        Day.objects.bulk_create(days)
        Slot.objects.bulk_create(slots)
        SlotEntry.objects.bulk_create(entries)
        for model, objects in configs.items():
            model.objects.bulk_create(objects)

        return routine


class RoutineCsvUploadSerializer(serializers.Serializer):
    """
    Upload of a CSV file with a routine
    """

    # The parser reports empty files, so that all file errors have the same format
    file = serializers.FileField(allow_empty_file=True)


class RoutineCsvErrorSerializer(serializers.Serializer):
    """
    An error in a CSV file, the position is null if it concerns the whole file
    """

    row = serializers.IntegerField(allow_null=True)
    line_start = serializers.IntegerField(allow_null=True)
    line_end = serializers.IntegerField(allow_null=True)
    column = serializers.CharField(allow_null=True)
    message = serializers.CharField()


class RoutineCsvErrorListSerializer(serializers.Serializer):
    """
    All errors found in a CSV file
    """

    errors = RoutineCsvErrorSerializer(many=True)


class ExerciseSuggestionSerializer(serializers.Serializer):
    """
    An exercise the user can choose for a name
    """

    id = serializers.IntegerField()
    name = serializers.CharField()


class UnmatchedExerciseSerializer(serializers.Serializer):
    """
    A name in a CSV file without a clear match
    """

    name = serializers.CharField()
    suggestions = ExerciseSuggestionSerializer(many=True)


class SlotEntryImportPreviewSerializer(SlotEntryImportSerializer):
    """
    Slot entry in the preview, the exercise is null if there is no clear match
    """

    exercise = serializers.IntegerField(allow_null=True)
    exercise_name = serializers.CharField()
    repetition_unit = serializers.IntegerField()
    weight_unit = serializers.IntegerField()

    # Never part of a CSV file
    max_set_nr_configs = None
    max_weight_configs = None
    max_rir_configs = None
    max_rest_configs = None

    class Meta(SlotEntryImportSerializer.Meta):
        fields = (
            'exercise',
            'exercise_name',
            'comment',
            'repetition_unit',
            'weight_unit',
            'set_nr_configs',
            'repetitions_configs',
            'max_repetitions_configs',
            'weight_configs',
            'rir_configs',
            'rest_configs',
        )


class SlotImportPreviewSerializer(serializers.Serializer):
    """
    Slot in the preview
    """

    entries = SlotEntryImportPreviewSerializer(many=True)


class DayImportPreviewSerializer(serializers.Serializer):
    """
    Day in the preview
    """

    name = serializers.CharField()
    is_rest = serializers.BooleanField()
    slots = SlotImportPreviewSerializer(many=True)


class RoutineImportPreviewSerializer(serializers.Serializer):
    """
    Content of a CSV file

    The days can be sent to the import endpoint once all exercises are set.
    """

    days = DayImportPreviewSerializer(many=True)
    unmatched = UnmatchedExerciseSerializer(many=True)


class SlotEntrySerializer(serializers.ModelSerializer):
    """
    Slot entry serializer
    """

    class Meta:
        model = SlotEntry
        fields = (
            'id',
            'slot',
            'exercise',
            'type',
            'repetition_unit',
            'repetition_rounding',
            'weight_unit',
            'weight_rounding',
            'order',
            'comment',
            'config',
        )


class SetConfigDataSerializer(serializers.Serializer):
    """
    SetConfigData serializer
    """

    slot_entry_id = serializers.IntegerField()
    exercise = serializers.IntegerField()
    sets = serializers.IntegerField()
    # Everything below is null wherever the slot entry has no config for it
    max_sets = serializers.IntegerField(allow_null=True)
    weight = DecimalOrIntegerField(max_digits=6, decimal_places=2, allow_null=True)
    max_weight = DecimalOrIntegerField(max_digits=6, decimal_places=2, allow_null=True)
    weight_unit = serializers.IntegerField(allow_null=True)
    weight_rounding = serializers.DecimalField(max_digits=4, decimal_places=2, allow_null=True)
    repetitions = DecimalOrIntegerField(max_digits=6, decimal_places=2, allow_null=True)
    max_repetitions = DecimalOrIntegerField(max_digits=6, decimal_places=2, allow_null=True)
    repetitions_unit = serializers.IntegerField(allow_null=True)
    repetitions_rounding = serializers.DecimalField(max_digits=4, decimal_places=2, allow_null=True)
    rir = DecimalOrIntegerField(max_digits=2, decimal_places=1, allow_null=True)
    max_rir = DecimalOrIntegerField(max_digits=2, decimal_places=1, allow_null=True)
    # max_digits=3 (not 2 like rir): RPE = 10 - RiR, so a RiR of 0 yields RPE 10,
    # which needs three digits to serialize.
    rpe = DecimalOrIntegerField(max_digits=3, decimal_places=1, allow_null=True)
    rest = DecimalOrIntegerField(max_digits=6, decimal_places=2, allow_null=True)
    max_rest = DecimalOrIntegerField(max_digits=6, decimal_places=2, allow_null=True)
    type = serializers.CharField()
    text_repr = serializers.CharField()
    text_repr_short = serializers.CharField()
    comment = serializers.CharField()


class SlotDataSerializer(serializers.Serializer):
    """
    Slot Data serializer
    """

    comment = serializers.CharField()
    is_superset = serializers.BooleanField()
    exercises = serializers.ListSerializer(child=serializers.IntegerField())
    sets = SetConfigDataSerializer(many=True)


class WorkoutDayDataDisplayModeSerializer(serializers.Serializer):
    """
    WorkoutDayData serializer - display mode
    """

    iteration = serializers.IntegerField()
    date = serializers.DateField()
    # Both null on the placeholder entries a fit_in_week routine pads the rest
    # of the week with: there is no day, and labels are per-date and sparse.
    label = serializers.CharField(allow_null=True)
    day = DaySerializer(allow_null=True)
    slots = SlotDataSerializer(many=True, source='slots_display_mode')


class WorkoutDayDataGymModeSerializer(serializers.Serializer):
    """
    WorkoutDayData serializer - gym mode
    """

    iteration = serializers.IntegerField()
    date = serializers.DateField()
    # See the display-mode serializer above: both are null on padding entries.
    label = serializers.CharField(allow_null=True)
    day = DaySerializer(allow_null=True)
    slots = SlotDataSerializer(many=True, source='slots_gym_mode')


class WorkoutSessionSerializer(serializers.ModelSerializer):
    """
    Workout session serializer
    """

    class Meta:
        model = WorkoutSession
        fields = (
            'id',
            'routine',
            'day',
            'notes',
            'impression',
            'datetime_start',
            'datetime_end',
        )

    def validate(self, attrs):
        """
        Run the model validation on the interval the request would end up with

        Sessions stored before the limit was introduced, or before it was lowered,
        stay editable as long as the request leaves their times alone.
        """
        start = attrs.get('datetime_start')
        end = attrs.get('datetime_end') if 'datetime_end' in attrs else None
        if self.instance:
            start = start or self.instance.datetime_start
            if 'datetime_end' not in attrs:
                end = self.instance.datetime_end
            if (start, end) == (self.instance.datetime_start, self.instance.datetime_end):
                return attrs
        else:
            start = start or timezone.now()

        try:
            WorkoutSession(datetime_start=start, datetime_end=end).clean()
        except DjangoValidationError as e:
            raise serializers.ValidationError({'datetime_end': e.messages})

        return attrs


class OwnerScopedSessionField(serializers.PrimaryKeyRelatedField):
    """
    A writeable session FK that only resolves UUIDs of sessions owned by the
    current user.

    If neither the request or an explicit context is available (e.g. a serializer
    instantiated for read-only display without a user context), the queryset
    becomes empty so that no FK can be set; reads continue to work because
    ``PrimaryKeyRelatedField`` only consults the queryset on write.
    """

    def get_queryset(self):
        user_id = self.context.get('user_id')
        if user_id is None:
            request = self.context.get('request')
            user = getattr(request, 'user', None) if request else None
            if user is not None and user.is_authenticated:
                user_id = user.pk
        if user_id is None:
            return WorkoutSession.objects.none()
        return WorkoutSession.objects.filter(user_id=user_id)


class WorkoutLogSerializer(serializers.ModelSerializer):
    """
    Workout log serializer
    """

    session = OwnerScopedSessionField(required=False, allow_null=True)

    class Meta:
        model = WorkoutLog
        fields = (
            'id',
            'date',
            'session',
            'routine',
            'iteration',
            'slot_entry',
            'next_log',
            'exercise',
            'repetitions_unit',
            'repetitions',
            'repetitions_target',
            'weight_unit',
            'weight',
            'weight_target',
            'rir',
            'rir_target',
            'rest',
            'rest_target',
            'notes',
        )

    def save(self, **kwargs):
        """
        Answer the model validation in WorkoutLog.save() with a 400
        """
        try:
            return super().save(**kwargs)
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.messages)


class LogDisplaySerializer(serializers.Serializer):
    """
    Log Display Data serializer
    """

    session = WorkoutSessionSerializer()
    logs = WorkoutLogSerializer(many=True)


class LogDataSerializer(serializers.Serializer):
    """
    Log Stats Data serializer
    """

    exercises = serializers.DictField()
    muscle = serializers.DictField()
    upper_body = serializers.DecimalField(max_digits=10, decimal_places=2)
    lower_body = serializers.DecimalField(max_digits=10, decimal_places=2)
    total = serializers.DecimalField(max_digits=10, decimal_places=2)


class GroupedLogDataSerializer(serializers.Serializer):
    """
    Log Stats Data serializer
    """

    iteration = serializers.DictField(child=LogDataSerializer())
    weekly = serializers.DictField(child=LogDataSerializer())
    daily = serializers.DictField(child=LogDataSerializer())
    mesocycle = LogDataSerializer()


class LogStatsDataSerializer(serializers.Serializer):
    """
    Log Stats Data serializer
    """

    intensity = GroupedLogDataSerializer()
    sets = GroupedLogDataSerializer()
    volume = GroupedLogDataSerializer()
