# Django
from django.core.exceptions import ValidationError
from django.utils.dateparse import (
    parse_date,
    parse_datetime,
)

# wger
from wger.core.models import Language


def validate_language_code(value):
    try:
        Language.objects.get(short_name=value)
    except Language.DoesNotExist:
        raise ValidationError(f'The language "{value}" does not exist in this wger database.')


def validate_iso_date(value):
    """
    Accept a date or datetime in ISO-8601 form.

    Django's `parse_datetime` covers full ISO-8601 (with or without timezone),
    `parse_date` covers the common short form `YYYY-MM-DD`. They return None
    on a non-matching string and raise ValueError for out-of-range components,
    so we test them in order.
    """
    try:
        valid = parse_datetime(value) is not None or parse_date(value) is not None
    except ValueError:
        valid = False
    if not valid:
        raise ValidationError(
            f'"{value}" is not a valid ISO-8601 date or datetime '
            f'(e.g. "2026-04-01" or "2026-04-01T00:00:00Z").'
        )
