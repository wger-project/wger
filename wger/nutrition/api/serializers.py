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
import logging

# Django
from django.conf import settings

# Third Party
from drf_spectacular.utils import extend_schema_field
from easy_thumbnails.exceptions import EasyThumbnailsError
from easy_thumbnails.files import get_thumbnailer
from rest_framework import serializers

# wger
from wger.core.api.serializers import (
    LanguageSerializer,
    LicenseSerializer,
)
from wger.nutrition.models import (
    Image,
    Ingredient,
    IngredientWeightUnit,
    LogItem,
    Meal,
    MealItem,
    NutritionPlan,
)
from wger.utils.api_schema import ThumbnailsSerializer
from wger.utils.url import make_absolute_url


logger = logging.getLogger(__name__)


class IngredientWeightUnitSerializer(serializers.ModelSerializer):
    """
    IngredientWeightUnit serializer
    """

    class Meta:
        model = IngredientWeightUnit
        fields = (
            'id',
            'uuid',
            'ingredient',
            'gram',
            'name',
        )


class IngredientImageSerializer(serializers.ModelSerializer):
    """
    Image serializer
    """

    ingredient_uuid = serializers.CharField(source='ingredient.uuid', read_only=True)
    ingredient_id = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Image
        fields = (
            'id',
            'uuid',
            'ingredient_id',
            'ingredient_uuid',
            'image',
            'created',
            'last_update',
            'size',
            'width',
            'height',
            'license',
            'license_title',
            'license_object_url',
            'license_author',
            'license_author_url',
            'license_derivative_source_url',
        )


class IngredientSerializer(serializers.ModelSerializer):
    """
    Ingredient serializer
    """

    weight_units = IngredientWeightUnitSerializer(source='ingredientweightunit_set', many=True)

    class Meta:
        model = Ingredient
        fields = (
            'id',
            'uuid',
            'remote_id',
            'source_name',
            'source_url',
            'code',
            'name',
            'common_name',
            'brand',
            'created',
            'last_update',
            'last_imported',
            'energy',
            'protein',
            'carbohydrates',
            'carbohydrates_sugar',
            'fat',
            'fat_saturated',
            'fiber',
            'sodium',
            'is_vegan',
            'is_vegetarian',
            'weight_units',
            'nutriscore',
            'license',
            'license_title',
            'license_object_url',
            'license_author',
            'license_author_url',
            'license_derivative_source_url',
            'language',
        )


class IngredientInfoSerializer(serializers.ModelSerializer):
    """
    Ingredient info serializer
    """

    weight_units = IngredientWeightUnitSerializer(source='ingredientweightunit_set', many=True)
    image = IngredientImageSerializer(read_only=True, allow_null=True)
    thumbnails = serializers.SerializerMethodField()
    # Declared explicitly instead of relying on Meta.depth, which builds an
    # anonymous nested serializer per relation. Both ended up named "Nested" in
    # the schema, so language was documented with the license's fields.
    language = LanguageSerializer(read_only=True)
    license = LicenseSerializer(read_only=True)

    class Meta:
        model = Ingredient
        fields = (
            'id',
            'uuid',
            'remote_id',
            'source_name',
            'source_url',
            'code',
            'name',
            'common_name',
            'brand',
            'created',
            'last_update',
            'last_imported',
            'energy',
            'protein',
            'carbohydrates',
            'carbohydrates_sugar',
            'fat',
            'fat_saturated',
            'fiber',
            'sodium',
            'is_vegan',
            'is_vegetarian',
            'nutriscore',
            'weight_units',
            'language',
            'license',
            'license_title',
            'license_object_url',
            'license_author',
            'license_author_url',
            'license_derivative_source_url',
            'image',
            'thumbnails',
        )

    @extend_schema_field(ThumbnailsSerializer(allow_null=True))
    def get_thumbnails(self, obj: Ingredient):
        if not hasattr(obj, 'image'):
            return None

        request = self.context.get('request')
        aliases = ['small', 'medium']
        result = {}

        thumbnailer = get_thumbnailer(obj.image.image)
        for alias in aliases:
            opts = settings.THUMBNAIL_ALIASES[''][alias]
            try:
                thumb = thumbnailer.get_thumbnail(opts)
            except (EasyThumbnailsError, OSError, ValueError):
                logger.warning('Could not generate thumbnails for image %s', obj.image.pk)
                return None
            result[alias] = make_absolute_url(thumb.url, request)
        return result


class MealItemSerializer(serializers.ModelSerializer):
    """
    MealItem serializer
    """

    meal = serializers.PrimaryKeyRelatedField(label='Nutrition plan', queryset=Meal.objects.all())

    class Meta:
        model = MealItem
        fields = (
            'id',
            'meal',
            'ingredient',
            'weight_unit',
            'order',
            'amount',
        )


class LogItemSerializer(serializers.ModelSerializer):
    """
    LogItem serializer
    """

    class Meta:
        model = LogItem
        fields = (
            'id',
            'plan',
            'meal',
            'ingredient',
            'weight_unit',
            'datetime',
            'amount',
            'comment',
        )


class MealItemInfoSerializer(serializers.ModelSerializer):
    """
    Meal Item info serializer
    """

    meal = serializers.PrimaryKeyRelatedField(read_only=True)
    ingredient = serializers.PrimaryKeyRelatedField(read_only=True)
    ingredient_obj = IngredientInfoSerializer(source='ingredient', read_only=True)
    # Nullable like the model's own column, which redeclaring the field here
    # would otherwise drop — weight_unit_obj below already says so.
    weight_unit = serializers.PrimaryKeyRelatedField(read_only=True, allow_null=True)
    weight_unit_obj = IngredientWeightUnitSerializer(
        source='weight_unit', read_only=True, allow_null=True
    )
    image = IngredientImageSerializer(source='ingredient.image', read_only=True, allow_null=True)

    class Meta:
        model = MealItem
        depth = 1
        fields = (
            'id',
            'meal',
            'ingredient',
            'ingredient_obj',
            'weight_unit',
            'weight_unit_obj',
            'image',
            'order',
            'amount',
        )


class MealSerializer(serializers.ModelSerializer):
    """
    Meal serializer
    """

    plan = serializers.PrimaryKeyRelatedField(
        label='Nutrition plan',
        queryset=NutritionPlan.objects.all(),
    )

    class Meta:
        model = Meal
        fields = ('id', 'plan', 'order', 'time', 'name')


class NutritionalValuesSerializer(serializers.Serializer):
    """
    Nutritional values serializer
    """

    energy = serializers.FloatField()
    protein = serializers.FloatField()
    carbohydrates = serializers.FloatField()
    # These four default to None on NutritionalValues, so they go out as null
    # for ingredients that don't carry the value
    carbohydrates_sugar = serializers.FloatField(allow_null=True)
    fat = serializers.FloatField()
    fat_saturated = serializers.FloatField(allow_null=True)
    fiber = serializers.FloatField(allow_null=True)
    sodium = serializers.FloatField(allow_null=True)


class IngredientValuesSerializer(NutritionalValuesSerializer):
    """
    Nutritional values for a given amount and unit of an ingredient.

    Carries the form errors instead of usable values when the amount or unit
    query parameters don't validate.
    """

    errors = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()),
        required=False,
    )


class MealInfoSerializer(serializers.ModelSerializer):
    """
    Meal info serializer
    """

    meal_items = MealItemInfoSerializer(source='mealitem_set', many=True)
    plan = serializers.PrimaryKeyRelatedField(read_only=True)
    nutritional_values = NutritionalValuesSerializer(
        source='get_nutritional_values',
        read_only=True,
    )

    class Meta:
        model = Meal
        fields = (
            'id',
            'plan',
            'order',
            'time',
            'name',
            'meal_items',
            'nutritional_values',
        )


class NutritionPlanSerializer(serializers.ModelSerializer):
    """
    Nutritional plan serializer
    """

    # nutritional_values = NutritionalValuesSerializer(source='get_nutritional_values.total')

    class Meta:
        model = NutritionPlan
        fields = (
            'id',
            'creation_date',
            'start',
            'end',
            'description',
            'only_logging',
            'goal_energy',
            'goal_protein',
            'goal_carbohydrates',
            'goal_fat',
            'goal_fiber',
            # 'nutritional_values',
        )


class NutritionPlanInfoSerializer(serializers.ModelSerializer):
    """
    Nutritional plan info serializer
    """

    meals = MealInfoSerializer(source='meal_set', many=True)

    class Meta:
        model = NutritionPlan
        depth = 1
        fields = (
            'id',
            'creation_date',
            'start',
            'end',
            'description',
            'only_logging',
            'goal_energy',
            'goal_protein',
            'goal_carbohydrates',
            'goal_fat',
            'goal_fiber',
            'meals',
        )
