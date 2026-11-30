# Settings

This directory contains configuration files and settings for the project.

You can add your own configuration files here, e.g. for development. Set
the `DJANGO_SETTINGS_MODULE` environment variable to point to the new settings
file. E.g.:

```bash
export DJANGO_SETTINGS_MODULE=settings.local_dev
python manage.py runserver
```

If you want to add settings that are not tracked by git, you can create a
`local_dev_extra.py` file, this will be imported  by `local_dev.py` if it exists.

## Ingredient statistics

`UPDATE_INGREDIENT_STATS_CELERY` defaults to `False`. Set it to `True` in
the environment to enable daily ingredient statistics updates at 03:00 UTC.
Scheduled execution requires a configured Celery worker and Celery Beat.

The task processes ingredients in batches of 500 and updates existing
statistics when rerun. Its proposed score is:

```text
2 × distinct users + meal items + 0.5 × has image + 0.5 × has units
```

To refresh statistics immediately without a Celery worker, run the following
with your configured Django settings and database:

```bash
uv run python manage.py shell -c "from wger.nutrition.tasks import update_ingredient_stats_task; print(update_ingredient_stats_task())"
```

Apply the IngredientStats migration before running the task.
This task prepares scores; search integration is a separate change.
