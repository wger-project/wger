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

# Standard Library

# Django
from django.conf import settings
from django.core.cache import cache
from django.db.models import Q

# Third Party
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import (
    status,
    viewsets,
)
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

# wger
from wger.manager.api.consts import BASE_CONFIG_FILTER_FIELDS
from wger.manager.api.filtersets import (
    WorkoutLogFilterSet,
    WorkoutSessionFilterSet,
)
from wger.manager.api.permissions import RoutinePermission
from wger.manager.api.renderers import CsvDownloadRenderer
from wger.manager.api.serializers import (
    DaySerializer,
    LogDisplaySerializer,
    LogStatsDataSerializer,
    MaxRepetitionsConfigSerializer,
    MaxRestConfigSerializer,
    MaxRiRConfigSerializer,
    MaxSetNrConfigSerializer,
    MaxWeightConfigSerializer,
    RepetitionsConfigSerializer,
    RestConfigSerializer,
    RiRConfigSerializer,
    RoutineCsvErrorListSerializer,
    RoutineCsvUploadSerializer,
    RoutineImportPreviewSerializer,
    RoutineImportSerializer,
    RoutineSerializer,
    RoutineStructureSerializer,
    SetNrConfigSerializer,
    SlotEntrySerializer,
    SlotSerializer,
    WeightConfigSerializer,
    WorkoutDayDataDisplayModeSerializer,
    WorkoutDayDataGymModeSerializer,
    WorkoutLogSerializer,
    WorkoutSessionSerializer,
)
from wger.manager.consts import MAX_IMPORT_FILE_SIZE
from wger.manager.csv_downloads import (
    exercises_response,
    template_response,
)
from wger.manager.csv_import import (
    RoutineCsvException,
    parse_routine_csv,
)
from wger.manager.csv_preview import build_preview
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
from wger.utils.cache import CacheKeyMapper
from wger.utils.viewsets import WgerOwnerObjectModelViewSet


def request_user_or_trainer_q(request):
    """
    Helper function to build a Q object for filtering objects by user or trainer.
    """
    trainer_identity_pk = request.session.get('trainer.identity', None)
    if trainer_identity_pk:
        return Q(user=request.user) | Q(user_id=trainer_identity_pk)
    return Q(user=request.user)


class RoutineViewSet(viewsets.ModelViewSet):
    """
    API endpoint for routine objects
    """

    serializer_class = RoutineSerializer
    permission_classes = [RoutinePermission]
    ordering_fields = '__all__'
    filterset_fields = (
        'name',
        'description',
        'created',
        'start',
        'end',
        'is_public',
        'is_template',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return Routine.objects.none()

        return Routine.objects.filter(
            request_user_or_trainer_q(request=self.request) | Q(is_public=True)
        )

    def perform_create(self, serializer):
        """
        Set the owner
        """
        serializer.save(user=self.request.user)

    def _date_sequence(self):
        """The date sequence, following the owner's sessions and logs only for the owner"""
        routine = self.get_object()
        return routine.get_date_sequence(with_history=routine.user == self.request.user)

    @extend_schema(responses={200: WorkoutDayDataDisplayModeSerializer(many=True)})
    @action(detail=True, url_path='date-sequence-display', pagination_class=None)
    def date_sequence_display_mode(self, request, pk):
        """
        Return the day sequence of the routine
        """
        cache_key = CacheKeyMapper.routine_api_date_sequence_display_key(pk, request.user.id)
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data)

        out = WorkoutDayDataDisplayModeSerializer(self._date_sequence(), many=True).data
        cache.set(cache_key, out, settings.WGER_SETTINGS['ROUTINE_CACHE_TTL'])

        return Response(out)

    @extend_schema(responses={200: WorkoutDayDataGymModeSerializer(many=True)})
    @action(detail=True, url_path='date-sequence-gym', pagination_class=None)
    def date_sequence_gym_mode(self, request, pk):
        """
        Return the day sequence of the routine
        """
        cache_key = CacheKeyMapper.routine_api_date_sequence_gym_key(pk, request.user.id)
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data)

        out = WorkoutDayDataGymModeSerializer(self._date_sequence(), many=True).data
        cache.set(cache_key, out, settings.WGER_SETTINGS['ROUTINE_CACHE_TTL'])

        return Response(out)

    @extend_schema(responses={200: RoutineStructureSerializer})
    @action(detail=True)
    def structure(self, request, pk):
        """
        Return the full object structure of the routine.
        """
        cache_key = CacheKeyMapper.routine_api_structure_key(pk, request.user.id)
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data)

        out = RoutineStructureSerializer(self.get_object()).data
        cache.set(cache_key, out, settings.WGER_SETTINGS['ROUTINE_CACHE_TTL'])
        return Response(out)

    @extend_schema(responses={200: LogDisplaySerializer(many=True)})
    @action(detail=True, url_path='logs', pagination_class=None)
    def logs(self, request, pk):
        """
        Returns the logs for the routine
        """
        cache_key = CacheKeyMapper.routine_api_logs(pk, request.user.id)
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data)

        out = LogDisplaySerializer(self.get_object().logs_display(), many=True).data
        cache.set(cache_key, out, settings.WGER_SETTINGS['ROUTINE_CACHE_TTL'])
        return Response(out)

    @extend_schema(responses={200: LogStatsDataSerializer})
    @action(detail=True, url_path='stats')
    def stats(self, request, pk):
        """
        Returns the logs for the routine
        """
        cache_key = CacheKeyMapper.routine_api_stats(pk, request.user.id)
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data)

        out = LogStatsDataSerializer(self.get_object().calculate_log_statistics()).data
        cache.set(cache_key, out, settings.WGER_SETTINGS['ROUTINE_CACHE_TTL'])

        return Response(out)

    @extend_schema(responses={(200, 'text/csv'): OpenApiTypes.STR})
    @action(
        detail=False,
        url_path='import-template',
        renderer_classes=[JSONRenderer, CsvDownloadRenderer],
        pagination_class=None,
    )
    def import_template(self, request):
        """
        Download a CSV file with an example routine, in the format of the import.
        """
        return template_response()

    @extend_schema(responses={(200, 'text/csv'): OpenApiTypes.STR})
    @action(
        detail=False,
        url_path='import-exercises',
        renderer_classes=[JSONRenderer, CsvDownloadRenderer],
        pagination_class=None,
    )
    def import_exercises(self, request):
        """
        Download a CSV file with the names of all exercises, to use them in an import.
        """
        return exercises_response()

    @extend_schema(
        request={'multipart/form-data': RoutineCsvUploadSerializer},
        responses={200: RoutineImportPreviewSerializer, 400: RoutineCsvErrorListSerializer},
    )
    @action(
        detail=False,
        methods=['post'],
        url_path='import-preview',
        parser_classes=[MultiPartParser],
        pagination_class=None,
    )
    def import_preview(self, request):
        """
        Read a routine from a CSV file, without saving anything.

        The days can be sent to the import endpoint. Exercises without a clear match are
        null and have to be set first, their names are listed with suggestions.
        """
        upload = RoutineCsvUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)

        try:
            # One byte more is enough for the parser to notice that the file is too large
            days = parse_routine_csv(upload.validated_data['file'].read(MAX_IMPORT_FILE_SIZE + 1))
        except RoutineCsvException as e:
            return Response(
                RoutineCsvErrorListSerializer({'errors': e.errors}).data,
                status=status.HTTP_400_BAD_REQUEST,
            )

        preview = build_preview(days, weight_unit=request.user.userprofile.weight_unit)
        return Response(RoutineImportPreviewSerializer(preview).data)

    @extend_schema(request=RoutineImportSerializer, responses={201: RoutineSerializer})
    @action(detail=False, methods=['post'], url_path='import', url_name='import')
    def import_routine(self, request):
        """
        Create a private routine with all its days, exercises and starting values.

        The payload uses the format of the structure endpoint. Either everything is
        created or nothing.
        """
        serializer = RoutineImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        routine = serializer.save(user=request.user)

        return Response(RoutineSerializer(routine).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def get_owner_objects():
        return []


class UserRoutineTemplateViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for routine template objects
    """

    serializer_class = RoutineSerializer
    permission_classes = [RoutinePermission]
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = ('name', 'description', 'created')

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return Routine.objects.none()

        # If the current user is a trainer, also return their templates.
        return Routine.templates.filter(request_user_or_trainer_q(request=self.request))


class PublicRoutineTemplateViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for public routine templates objects
    """

    serializer_class = RoutineSerializer
    permission_classes = [RoutinePermission]
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = ('name', 'description', 'created')

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        return Routine.public.all()


class WorkoutSessionViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for workout sessions objects
    """

    serializer_class = WorkoutSessionSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_class = WorkoutSessionFilterSet

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """

        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return WorkoutSession.objects.none()

        return WorkoutSession.objects.filter(user=self.request.user)

    # def create(self, request, *args, **kwargs):
    #     super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        """
        Set the owner
        """
        serializer.save(user=self.request.user)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(Routine, 'routine'), (Day, 'day')]


class WorkoutLogViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for workout log objects
    """

    serializer_class = WorkoutLogSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_class = WorkoutLogFilterSet

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return WorkoutLog.objects.none()

        return WorkoutLog.objects.filter(user=self.request.user)

    def perform_create(self, serializer: WorkoutLogSerializer):
        """
        Set the owner
        """
        serializer.save(user=self.request.user)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [
            (Routine, 'routine'),
            (WorkoutSession, 'session'),
            (SlotEntry, 'slot_entry'),
            (WorkoutLog, 'next_log'),
        ]


class RoutineDayViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for routine day objects
    """

    serializer_class = DaySerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'id',
        'routine',
        'order',
        'name',
        'description',
        'is_rest',
        'need_logs_to_advance',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return Day.objects.none()

        return Day.objects.filter(routine__user=self.request.user)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(Routine, 'routine')]


class SlotViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for routine slot objects
    """

    serializer_class = SlotSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'day',
        'order',
        'comment',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return Slot.objects.none()

        return Slot.objects.filter(day__routine__user=self.request.user)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(Day, 'day')]


class SlotEntryViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for routine slot entry objects
    """

    serializer_class = SlotEntrySerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'slot',
        'exercise',
        'type',
        'repetition_unit',
        'repetition_rounding',
        'weight_unit',
        'weight_rounding',
        'order',
        'comment',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return SlotEntry.objects.none()

        return SlotEntry.objects.filter(slot__day__routine__user=self.request.user)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(Slot, 'slot')]


class AbstractConfigViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for weight config objects
    """

    is_private = True
    ordering_fields = '__all__'
    filterset_fields = BASE_CONFIG_FILTER_FIELDS

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(SlotEntry, 'slot_entry')]


class WeightConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for weight config objects
    """

    serializer_class = WeightConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return WeightConfig.objects.none()

        return WeightConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)


class MaxWeightConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for max weight config objects
    """

    serializer_class = MaxWeightConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return MaxWeightConfig.objects.none()

        return MaxWeightConfig.objects.filter(
            slot_entry__slot__day__routine__user=self.request.user
        )


class RepetitionsConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for reps config objects
    """

    serializer_class = RepetitionsConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return RepetitionsConfig.objects.none()

        return RepetitionsConfig.objects.filter(
            slot_entry__slot__day__routine__user=self.request.user
        )


class MaxRepetitionsConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for max reps config objects
    """

    serializer_class = MaxRepetitionsConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return MaxRepetitionsConfig.objects.none()

        return MaxRepetitionsConfig.objects.filter(
            slot_entry__slot__day__routine__user=self.request.user
        )


class SetsConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for set config objects
    """

    serializer_class = SetNrConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return SetsConfig.objects.none()

        return SetsConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)


class MaxSetsConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for max set config objects
    """

    serializer_class = MaxSetNrConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return MaxSetsConfig.objects.none()

        return MaxSetsConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)


class RestConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for set config objects
    """

    serializer_class = RestConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return RestConfig.objects.none()

        return RestConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)


class MaxRestConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for max rest config objects
    """

    serializer_class = MaxRestConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return MaxRestConfig.objects.none()

        return MaxRestConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)


class RiRConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for set config objects
    """

    serializer_class = RiRConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return RiRConfig.objects.none()

        return RiRConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)


class MaxRiRConfigViewSet(AbstractConfigViewSet):
    """
    API endpoint for set config objects
    """

    serializer_class = MaxRiRConfigSerializer

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return MaxRiRConfig.objects.none()

        return MaxRiRConfig.objects.filter(slot_entry__slot__day__routine__user=self.request.user)
