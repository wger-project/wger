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
import logging
import math
from collections import defaultdict
from random import randint

# Django
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import (
    Case,
    DateField,
    F,
    Max,
    Q,
    Value,
    When,
)
from django.utils import timezone

# Third Party
import requests
from celery import group
from celery.schedules import crontab

# wger
from wger.celery_configuration import app
from wger.core.api.min_server_version import check_min_server_version
from wger.nutrition.api.endpoints import INGREDIENTS_ENDPOINT
from wger.nutrition.models import (
    Image,
    IngredientStats,
    IngredientWeightUnit,
    LogItem,
    MealItem,
)
from wger.nutrition.sync import (
    download_ingredient_dump,
    download_ingredient_images,
    export_ingredient_dump,
    fetch_ingredient_image,
    sync_ingredients,
    sync_ingredients_from_dump,
)
from wger.utils.requests import (
    wger_headers,
    wger_request_timeout,
)
from wger.utils.url import make_uri


logger = logging.getLogger(__name__)


ID_RANGE_SIZE = 25_000
"""Approx. ingredients processed per parallel celery worker.

We split the id space [0, max_id] into chunks of this size and dispatch one
task per chunk via celery group. Within each chunk, sync_ingredients() walks
via cursor pagination — fast at any catalogue size.
"""


@app.task
def fetch_ingredient_image_task(pk: int):
    """
    Fetches the ingredient image from an upstream wger server (or Open Food Facts)
    if it is not available locally.
    """
    fetch_ingredient_image(pk)


@app.task
def fetch_all_ingredient_images_task():
    """
    Fetches all ingredient image from an upstream wger server (or Open Food Facts)
    if they are not available locally
    """
    download_ingredient_images(logger.info)


@app.task(
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={'max_retries': 5},
)
def sync_ingredient_id_range_task(
    id_gte: int,
    id_lt: int,
    remote_url: str | None = None,
    language_codes: str | None = None,
):
    """
    Sync the ingredients in `[id_gte, id_lt)` via the cursor endpoint.

    One celery worker handles one slice of the id space. Cursor pagination
    inside the slice means each page is an indexed lookup (O(log n)), so the
    overall load on the remote scales linearly with the catalogue size — no
    deep-OFFSET penalty.

    Idempotent: `update_or_create` in `_sync_ingredient_from_api_data` makes
    re-running the same range safe. A failed worker simply retries (autoretry
    above) or is replayed by celery without leaving the local DB inconsistent.
    """
    remote = remote_url or settings.WGER_SETTINGS['WGER_INSTANCE']
    logger.info(f'Sync id range [{id_gte}, {id_lt})')
    sync_ingredients(
        logger.info,
        remote_url=remote,
        language_codes=language_codes,
        id_gte=id_gte,
        id_lt=id_lt,
    )


@app.task
def sync_all_ingredients_chunked_task(
    language_codes: str | None = None,
    remote_url: str | None = None,
):
    """
    Orchestrator: splits the id space into ranges of `ID_RANGE_SIZE` rows each
    and dispatches a parallel task per range. Each worker uses cursor
    pagination internally (see sync_ingredient_id_range_task).

    Replaces the previous OFFSET-based chunking, which scaled quadratically
    with catalogue size and triggered minute-long queries on the remote at
    high page numbers.
    """

    remote = remote_url or settings.WGER_SETTINGS['WGER_INSTANCE']

    try:
        check_min_server_version(remote)
    except CommandError as e:
        logger.error(f'Ingredient sync aborted, server incompatible: {e}')
        return None

    # Find the highest existing id on the remote so we know how far to chunk.
    url = make_uri(
        INGREDIENTS_ENDPOINT,
        server_url=remote,
        query={'ordering': '-id', 'limit': 1},
    )
    data = requests.get(url, headers=wger_headers(), timeout=wger_request_timeout()).json()
    if data.get('count', 0) == 0:
        logger.info('Remote has no ingredients, nothing to sync.')
        return None

    max_id = data['results'][0]['id']
    total = data['count']
    logger.info(
        f'Start sync: {total} ingredients up to id={max_id}, chunk size={ID_RANGE_SIZE} rows.'
    )

    # Dispatch one task per id range. The last range covers max_id; ranges
    # past max_id never execute because no rows match.
    tasks = []
    for start in range(0, max_id + 1, ID_RANGE_SIZE):
        end = start + ID_RANGE_SIZE
        tasks.append(sync_ingredient_id_range_task.s(start, end, remote, language_codes))
    group(*tasks).apply_async()

    return None


@app.task(
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={'max_retries': 3},
)
def sync_ingredients_bulk_or_api_task():
    """
    Sync ingredients from a remote wger instance.

    Tries to download a bulk JSONL dump first. If the dump is not available
    (e.g. the remote server hasn't generated one), falls back to the paginated
    API sync.
    """
    try:
        check_min_server_version(settings.WGER_SETTINGS['WGER_INSTANCE'])
    except CommandError as e:
        logger.error(f'Ingredient sync aborted, server incompatible: {e}')
        return

    try:
        file_path = download_ingredient_dump(logger.info)
        try:
            sync_ingredients_from_dump(logger.info, file_path)
        finally:
            file_path.unlink(missing_ok=True)
    except FileNotFoundError:
        logger.info('Bulk dump not available, falling back to API sync.')
        sync_all_ingredients_chunked_task.delay()


@app.task
def export_ingredients_dump_task():
    """
    Export all ingredients as a gzipped JSONL file for bulk synchronization.
    """
    export_ingredient_dump(logger.info)


@app.task
def sync_off_daily_delta():
    """
    Fetches OFF's daily delta product updates
    """
    call_command('import-off-products', '--delta-updates')


STATS_MIN_USERS = 2
"""Ingredients used by fewer distinct users get no usage score and no stats row"""

STATS_MAX_WEIGHTED_USERS = 20
"""Cap on the weighted users, so a few staples can't entrench themselves at the top"""

STATS_HALF_LIFE_DAYS = 365
"""A user's weight halves for every year since their most recent use"""

STATS_IMAGE_BONUS = 0.25
STATS_UNITS_BONUS = 0.25


def ingredient_usage_weight(last_use: datetime.date, today: datetime.date) -> float:
    """
    Recency weight of one user: 1.0 if they used the ingredient today, 0.5 a year ago
    """
    age_days = max((today - last_use).days, 0)
    return 0.5 ** (age_days / STATS_HALF_LIFE_DAYS)


def ingredient_score(
    user_count: int,
    weighted_users: float,
    has_image: bool,
    has_units: bool,
) -> float:
    """
    score = usage_score + 0.25 * has_image + 0.25 * has_units

    usage_score = ln(1 + min(weighted_users, 20)) with at least 2 users, otherwise 0.
    The threshold uses the unweighted user count.
    """
    usage_score = 0.0
    if user_count >= STATS_MIN_USERS:
        usage_score = math.log1p(min(weighted_users, STATS_MAX_WEIGHTED_USERS))

    return usage_score + STATS_IMAGE_BONUS * has_image + STATS_UNITS_BONUS * has_units


def _remember_last_use(
    last_use: dict[int, dict[int, datetime.date]],
    ingredient_id: int,
    user_id: int,
    day: datetime.date,
):
    """Keep the most recent day a user used an ingredient"""
    if day > last_use[ingredient_id].get(user_id, datetime.date.min):
        last_use[ingredient_id][user_id] = day


@app.task
def update_ingredient_stats_task(batch_size: int = 500):
    """
    Refresh the ranking statistics of the ingredients that are in use

    Every distinct user who logged an ingredient or has it in a nutrition plan
    counts once, weighted by how recently they used it. Only ingredients with at
    least STATS_MIN_USERS users get a row: search treats a missing row as a score
    of 0, so ingredients used by a single person are not distinguishable from
    unused ones. Rows of ingredients that dropped below that are removed.
    """
    if batch_size < 1:
        raise ValueError('batch_size must be greater than zero')

    started = timezone.now()
    today = started.date()

    # Only ingredients in a diary or a plan can reach the user threshold
    used_ids = sorted(
        set(LogItem.objects.order_by().values_list('ingredient_id', flat=True).distinct())
        | set(MealItem.objects.order_by().values_list('ingredient_id', flat=True).distinct())
    )

    # A plan that is still running (no end, or ending today or later) counts as
    # used today, an ended plan as used on its end date
    plan_last_use = Case(
        When(Q(meal__plan__end__isnull=True) | Q(meal__plan__end__gte=today), then=Value(today)),
        default=F('meal__plan__end'),
        output_field=DateField(),
    )

    stored = 0
    for offset in range(0, len(used_ids), batch_size):
        ingredient_ids = used_ids[offset : offset + batch_size]

        # Most recent use per ingredient and user, so every user counts once
        last_use: dict[int, dict[int, datetime.date]] = defaultdict(dict)

        diary = (
            LogItem.objects.filter(ingredient_id__in=ingredient_ids)
            .order_by()
            .values('ingredient_id', 'plan__user_id')
            .annotate(latest=Max('datetime'))
            .values_list('ingredient_id', 'plan__user_id', 'latest')
        )
        for ingredient_id, user_id, latest in diary:
            # Diary entries dated in the future count as today
            _remember_last_use(last_use, ingredient_id, user_id, min(latest, started).date())

        plans = (
            MealItem.objects.filter(ingredient_id__in=ingredient_ids)
            .order_by()
            .values('ingredient_id', 'meal__plan__user_id')
            .annotate(latest=Max(plan_last_use))
            .values_list('ingredient_id', 'meal__plan__user_id', 'latest')
        )
        for ingredient_id, user_id, latest in plans:
            _remember_last_use(last_use, ingredient_id, user_id, latest)

        scored = {
            ingredient_id: users
            for ingredient_id, users in last_use.items()
            if len(users) >= STATS_MIN_USERS
        }
        if not scored:
            continue

        with_images = set(
            Image.objects.filter(ingredient_id__in=list(scored))
            .exclude(image='')
            .values_list('ingredient_id', flat=True)
        )
        with_units = set(
            IngredientWeightUnit.objects.filter(ingredient_id__in=list(scored)).values_list(
                'ingredient_id', flat=True
            )
        )

        updated_at = timezone.now()
        stats = []
        for ingredient_id, users in scored.items():
            weighted_users = sum(ingredient_usage_weight(day, today) for day in users.values())
            has_image = ingredient_id in with_images
            has_units = ingredient_id in with_units

            stats.append(
                IngredientStats(
                    ingredient_id=ingredient_id,
                    user_count=len(users),
                    weighted_users=weighted_users,
                    has_image=has_image,
                    has_units=has_units,
                    score=ingredient_score(len(users), weighted_users, has_image, has_units),
                    last_update=updated_at,
                )
            )

        # Insert new rows or replace old values, so reruns are safe
        IngredientStats.objects.bulk_create(
            stats,
            batch_size=batch_size,
            update_conflicts=True,
            unique_fields=['ingredient'],
            update_fields=[
                'user_count',
                'weighted_users',
                'has_image',
                'has_units',
                'score',
                'last_update',
            ],
        )
        stored += len(stats)

    # Rows not written in this run belong to ingredients below the threshold now
    removed, _ = IngredientStats.objects.filter(last_update__lt=started).delete()

    logger.info('Updated statistics for %s ingredients, removed %s', stored, removed)
    return stored


@app.on_after_finalize.connect
def setup_periodic_tasks(sender, **kwargs):

    # Sync ingredients via celery once a month (prefers bulk dump, falls back to API)
    if settings.WGER_SETTINGS['SYNC_INGREDIENTS_CELERY']:
        sender.add_periodic_task(
            crontab(
                hour=str(randint(0, 23)),
                minute=str(randint(0, 59)),
                day_of_month=str(randint(1, 28)),
            ),
            sync_ingredients_bulk_or_api_task.s(),
            name='Sync ingredients',
        )

    # Generate the ingredient export on the 1st and 15th of every month
    if settings.WGER_SETTINGS['EXPORT_INGREDIENTS_BULK_CELERY']:
        sender.add_periodic_task(
            crontab(
                hour=str(randint(0, 23)),
                minute=str(randint(0, 59)),
                day_of_month='1,15',
            ),
            export_ingredients_dump_task.s(),
            name='Export ingredients bulk dump',
        )

    # Sync the OFF daily delta updates once a day
    if settings.WGER_SETTINGS['SYNC_OFF_DAILY_DELTA_CELERY']:
        sender.add_periodic_task(
            crontab(
                hour=str(randint(0, 23)),
                minute=str(randint(0, 59)),
            ),
            sync_off_daily_delta.s(),
            name='Sync OFF daily delta updates',
        )

    # Refresh the ingredient ranking statistics once a week
    if settings.WGER_SETTINGS['UPDATE_INGREDIENT_STATS_CELERY']:
        sender.add_periodic_task(
            crontab(
                hour=str(randint(0, 23)),
                minute=str(randint(0, 59)),
                day_of_week=str(randint(0, 6)),
            ),
            update_ingredient_stats_task.s(),
            name='Update ingredient statistics',
        )
