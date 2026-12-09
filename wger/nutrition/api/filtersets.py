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
from django.contrib.postgres.search import (
    TrigramSimilarity,
    TrigramStrictWordSimilarity,
)
from django.db.models import (
    Case,
    Exists,
    F,
    FloatField,
    IntegerField,
    OuterRef,
    Q,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _

# Third Party
from django_filters import rest_framework as filters

# wger
from wger.core.models import Language
from wger.nutrition.models import (
    Ingredient,
    LogItem,
)
from wger.utils.db import (
    PostgresILikeContains,
    PostgresILikeExact,
    PostgresILikeStartsWith,
    is_postgres_db,
)
from wger.utils.language import load_language


logger = logging.getLogger(__name__)


def _has_literal_trigram(value: str) -> bool:
    """Return whether a substring lookup has a guaranteed indexable trigram."""
    consecutive = 0
    for character in value:
        consecutive = consecutive + 1 if character.isalnum() else 0
        if consecutive == 3:
            return True
    return False


def _rank_by_global_score() -> bool:
    """
    Whether search orders equally good matches by the global usage score

    Off by default (INGREDIENT_SEARCH_GLOBAL_SCORE), so search keeps its previous
    order until an instance enables it.
    """
    return settings.WGER_SETTINGS['INGREDIENT_SEARCH_GLOBAL_SCORE']


def _global_score():
    """
    The precomputed usage score of an ingredient, 0 if it has no stats yet

    IngredientStats rows are written by update_ingredient_stats_task. Until that
    task has run, every ingredient scores 0 and the search order is unchanged.
    """
    return Coalesce(F('stats__score'), Value(0.0), output_field=FloatField())


class LogItemFilterSet(filters.FilterSet):
    class Meta:
        model = LogItem
        fields = {
            'datetime': ['exact', 'date', 'gt', 'gte', 'lt', 'lte'],
            'amount': ['exact'],
            'ingredient': ['exact'],
            'plan': ['exact'],
            'weight_unit': ['exact'],
        }


class IngredientOverviewFilterSet(filters.FilterSet):
    """
    Filters of the public HTML ingredient overview

    Only what the page offers, the barcode filters of IngredientFilterSet would
    fetch from OFF without the API throttle.
    """

    class Meta:
        model = Ingredient
        fields = {
            'is_vegan': ['exact'],
            'is_vegetarian': ['exact'],
        }


class IngredientFilterSet(filters.FilterSet):
    code = filters.CharFilter(method='search_barcode')
    name__search = filters.CharFilter(method='search_name_fulltext')
    language__code = filters.CharFilter(
        method='search_languagecode',
        help_text=(
            'Filter by language code. Multiple values may be separated by commas. '
            'Unknown codes are ignored.'
        ),
    )

    def search_barcode(self, queryset, name, value):
        """
        'exact' search for the barcode.

        It this is not known locally, try fetching the result from OFF
        """

        if not value:
            return queryset

        result = queryset.filter(code=value)
        if not result.exists():
            logger.debug('barcode not found locally, trying to fetch ingredient from OFF')
            ingredient = Ingredient.fetch_ingredient_from_off(value)
            if ingredient is not None:
                result = queryset.filter(pk=ingredient.pk)

        return result

    def search_name_fulltext(self, queryset, name, value):
        """
        Try a barcode lookup first, then perform a fulltext search when Postgres is available
        """

        # If a numeric value looks like a barcode (EAN-8, UPC-A, EAN-13, GTIN-14),
        # try an exact barcode lookup first.
        if value.isdigit() and len(value) in (8, 12, 13, 14):
            barcode_qs = self.search_barcode(queryset, 'code', value)

            if barcode_qs.exists():
                return barcode_qs

        if is_postgres_db():
            if not any(character.isalnum() for character in value):
                return queryset.none()

            # A trigram index cannot accelerate unrestricted one- or two-character
            # substring patterns. Exact matching still supports valid short names.
            if len(value) < 3:
                exact = PostgresILikeExact(F('name'), value)
                queryset = queryset.filter(exact)
                if not _rank_by_global_score():
                    return queryset.order_by('name', 'id')
                return queryset.alias(global_score=_global_score()).order_by(
                    '-global_score', 'name', 'id'
                )

            # 'id' breaks ties: names repeat thousands of times, and tied rows
            # come back in any order, so LIMIT picks a different subset each time
            exact = PostgresILikeExact(F('name'), value)
            starts_with = PostgresILikeStartsWith(F('name'), value)
            contains = PostgresILikeContains(F('name'), value)

            candidates = Q(name__trigram_similar=value)
            # Whole-name similarity already retrieves specific multi-word queries;
            # the extra substring scan is useful for single terms in long names.
            if len(value.split(maxsplit=1)) == 1 and _has_literal_trigram(value):
                candidates |= contains

            results = (
                queryset.filter(candidates)
                .annotate(
                    word_similarity=TrigramStrictWordSimilarity(value, 'name'),
                    similarity=TrigramSimilarity('name', value),
                )
                .annotate(
                    match_rank=Case(
                        When(exact, then=Value(3)),
                        When(starts_with, then=Value(2)),
                        When(word_similarity=1, then=Value(1)),
                        default=Value(0),
                        output_field=IntegerField(),
                    ),
                )
            )
            if not _rank_by_global_score():
                return results.order_by('-match_rank', '-similarity', 'name', 'id')

            return (
                results
                # Within the exact, prefix and whole-word buckets, commonly used
                # ingredients come first: "milk" can match thousands of rows with
                # the same name and similarity. Fuzzy matches (bucket 0) stay
                # ordered by similarity, so a popular but poorly matching
                # ingredient cannot jump ahead of a close typo match.
                .alias(
                    global_score=Case(
                        When(match_rank__gte=1, then=_global_score()),
                        default=Value(0.0),
                        output_field=FloatField(),
                    ),
                ).order_by('-match_rank', '-global_score', '-similarity', 'name', 'id')
            )
        else:
            # Explicit order_by('name') because the viewset strips Meta.ordering.
            # Search results are small, so sorting them is cheap.
            queryset = queryset.filter(name__icontains=value)
            if not _rank_by_global_score():
                return queryset.order_by('name', 'id')
            return queryset.alias(global_score=_global_score()).order_by(
                '-global_score', 'name', 'id'
            )

    def search_languagecode(self, queryset, name, value):
        """
        Filter based on language codes, not IDs

        Also accepts a comma-separated list of codes. Unknown codes are ignored
        and duplicates removed.
        """
        languages = []
        for code in set(value.split(',')):
            try:
                languages.append(load_language(code, default_to_english=False))
            except Language.DoesNotExist:
                pass
        if languages:
            queryset = queryset.filter(language__in=languages)

        return queryset

    class Meta:
        model = Ingredient
        fields = {
            'id': ['exact', 'in', 'gt', 'gte', 'lt', 'lte'],
            'uuid': ['exact'],
            'code': ['exact'],
            'source_name': ['exact'],
            'name': ['exact'],
            'energy': ['exact'],
            'protein': ['exact'],
            'carbohydrates': ['exact'],
            'carbohydrates_sugar': ['exact'],
            'fat': ['exact'],
            'fat_saturated': ['exact'],
            'fiber': ['exact'],
            'sodium': ['exact'],
            'is_vegan': ['exact'],
            'is_vegetarian': ['exact'],
            'nutriscore': ['exact', 'in', 'gt', 'gte', 'lt', 'lte'],
            'created': ['exact', 'gt', 'lt'],
            'last_update': ['exact', 'gt', 'lt'],
            'last_imported': ['exact', 'gt', 'lt'],
            'language': ['exact', 'in'],
            'license': ['exact'],
            'license_author': ['exact'],
        }


class IngredientSearchFilterSet(IngredientFilterSet):
    prioritize_history = filters.BooleanFilter(
        method='rank_personal_history',
        help_text=_(
            'With name__search, prioritize ingredients previously logged by the authenticated '
            'user. Defaults to false. Ignored for anonymous requests. Explicit ordering '
            'takes precedence.'
        ),
    )

    def rank_personal_history(self, queryset, name, value):
        """Prepend personal diary usage while retaining the existing search ordering."""
        if (
            not value
            or not self.form.cleaned_data.get('name__search')
            or self.request is None
            or not self.request.user.is_authenticated
        ):
            return queryset

        history = LogItem.objects.filter(
            ingredient_id=OuterRef('pk'),
            plan__user=self.request.user,
        )
        ordering = queryset.query.order_by or ('name', 'id')
        return queryset.alias(previously_logged=Exists(history)).order_by(
            '-previously_logged', *ordering
        )
