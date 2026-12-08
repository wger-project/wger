# Django
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import (
    BaseCommand,
    CommandError,
)

# wger
from wger.utils.url import update_site_from_url


"""
Sets the site URL
"""


class Command(BaseCommand):
    help = 'Sets the site URL from settings.SITE_URL, this is used e.g. for password reset emails'

    def handle(self, *args, **options):
        if not settings.SITE_URL:
            return

        try:
            domain = update_site_from_url(settings.SITE_URL)
        except ValidationError:
            raise CommandError('Please set a valid URL for SITE_URL')

        self.stdout.write(self.style.SUCCESS(f'Set site URL to {domain}'))
