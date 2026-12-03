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
from io import StringIO
from unittest import mock

# Django
from django.core.management import call_command

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gallery.models import Image


VALID = {'valid': True, 'issue_type': None, 'message': 'Valid image'}


def invalid(issue_type: str) -> dict:
    return {'valid': False, 'issue_type': issue_type, 'message': f'{issue_type} message'}


@mock.patch('wger.gallery.management.commands.check_gallery_images.validate_gallery_image')
class CheckGalleryImagesCommandTestCase(WgerTestCase):
    """
    Tests the check_gallery_images command
    """

    def run_command(self, *args) -> str:
        out = StringIO()
        call_command('check_gallery_images', *args, stdout=out)
        return out.getvalue()

    def test_checks_every_image(self, mock_validate):
        """Every image is validated and the summary counts them"""
        mock_validate.return_value = VALID

        output = self.run_command()

        checked = {call.args[0].pk for call in mock_validate.call_args_list}
        self.assertEqual(checked, set(Image.objects.values_list('pk', flat=True)))
        self.assertIn(f'Valid images: {Image.objects.count()}', output)

    def test_verbose_lists_the_valid_images(self, mock_validate):
        """Valid images are only listed with --verbose"""
        mock_validate.return_value = VALID
        image = Image.objects.first()

        self.assertNotIn(f'✓ Image {image.id}', self.run_command())
        self.assertIn(f'✓ Image {image.id}: Valid image', self.run_command('--verbose'))

    def test_user_id_limits_the_images(self, mock_validate):
        """--user-id only validates that user's images"""
        mock_validate.return_value = VALID

        self.run_command('--user-id', '2')

        checked = {call.args[0].pk for call in mock_validate.call_args_list}
        self.assertEqual(checked, set(Image.objects.filter(user_id=2).values_list('pk', flat=True)))

    def test_no_images(self, mock_validate):
        """Without images nothing is validated"""
        output = self.run_command('--user-id', '99')

        self.assertIn('No gallery images found', output)
        mock_validate.assert_not_called()

    def test_delete_invalid_with_dry_run_is_refused(self, mock_validate):
        """--delete-invalid together with --dry-run does nothing"""
        mock_validate.return_value = invalid('corrupted')
        count = Image.objects.count()

        output = self.run_command('--delete-invalid', '--dry-run')

        self.assertIn('Cannot use --delete-invalid with --dry-run', output)
        mock_validate.assert_not_called()
        self.assertEqual(Image.objects.count(), count)

    def test_invalid_images_are_kept_without_delete_option(self, mock_validate):
        """Without --delete-invalid, invalid images stay in the database"""
        mock_validate.return_value = invalid('corrupted')
        count = Image.objects.count()

        self.run_command()

        self.assertEqual(Image.objects.count(), count)

    def test_delete_invalid_removes_only_invalid_images(self, mock_validate):
        """--delete-invalid deletes the invalid images and keeps the valid ones"""
        keep = Image.objects.first().pk
        mock_validate.side_effect = lambda img: VALID if img.pk == keep else invalid('corrupted')

        self.run_command('--delete-invalid')

        self.assertEqual(list(Image.objects.values_list('pk', flat=True)), [keep])

    def test_summary_breaks_down_the_issues(self, mock_validate):
        """The summary counts each issue type and errors during validation"""
        mock_validate.side_effect = [invalid('animated'), invalid('oversized'), ValueError('boom')]

        output = self.run_command()

        self.assertIn('Invalid images: 3', output)
        self.assertIn('Animated images: 1', output)
        self.assertIn('Oversized files: 1', output)
        self.assertIn('Unexpected error - boom', output)
