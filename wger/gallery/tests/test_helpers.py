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
import os
import tempfile
from io import BytesIO
from unittest import skipUnless

# Django
from django.core.files.base import ContentFile
from django.core.files.storage import (
    InMemoryStorage,
    default_storage,
)
from django.test import (
    SimpleTestCase,
    override_settings,
)
from django.utils._os import safe_join

# Third Party
from PIL import (
    Image,
    features,
)

# wger
from wger.gallery.helpers import validate_gallery_image
from wger.gallery.models import Image as GalleryImage


MAX_BYTES = 20 * 1024 * 1024


class NoPathStorage(InMemoryStorage):
    """Storage without local paths, like S3"""

    def path(self, name):
        raise NotImplementedError("This backend doesn't support absolute paths.")

    def _relative_path(self, name):
        return os.path.relpath(safe_join(self.location, name), self.location)


class ValidateGalleryImageTestCase(SimpleTestCase):
    """
    Tests validate_gallery_image on files in a temporary filesystem storage
    """

    def setUp(self):
        media_root = tempfile.TemporaryDirectory()
        self.addCleanup(media_root.cleanup)
        self.media_root = media_root.name
        storage_settings = self.settings(
            MEDIA_ROOT=self.media_root,
            STORAGES={
                'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
            },
        )
        storage_settings.enable()
        self.addCleanup(storage_settings.disable)

    def gallery_image(self, name: str) -> GalleryImage:
        gallery_image = GalleryImage()
        gallery_image.image.name = name
        return gallery_image

    def save_image(self, name: str, fmt: str, **kwargs) -> GalleryImage:
        frames = kwargs.pop('frames', None)
        img = Image.new('RGB', (10, 10), 'red')
        if frames:
            kwargs.update(save_all=True, append_images=[Image.new('RGB', (10, 10), 'blue')])
        img.save(os.path.join(self.media_root, name), fmt, **kwargs)
        return self.gallery_image(name)

    def write_bytes(self, name: str, size: int) -> GalleryImage:
        with open(os.path.join(self.media_root, name), 'wb') as f:
            f.truncate(size)
        return self.gallery_image(name)

    def assert_issue(self, gallery_image: GalleryImage, issue_type: str | None):
        result = validate_gallery_image(gallery_image)
        self.assertEqual(result['issue_type'], issue_type, result['message'])
        self.assertEqual(result['valid'], issue_type is None)

    def test_supported_static_formats_are_valid(self):
        """JPEG, PNG and static WEBP pass"""
        for name, fmt in (('a.jpg', 'JPEG'), ('a.png', 'PNG'), ('a.webp', 'WEBP')):
            with self.subTest(fmt=fmt):
                self.assert_issue(self.save_image(name, fmt), None)

    def test_animated_webp(self):
        """An animated WEBP is reported as animated"""
        self.assert_issue(self.save_image('a.webp', 'WEBP', frames=2), 'animated')

    def test_animated_png(self):
        """An animated PNG is reported as animated, like on upload"""
        self.assert_issue(self.save_image('a.png', 'PNG', frames=2), 'animated')

    @skipUnless(features.check('avif'), 'Pillow was built without AVIF support')
    def test_avif_is_valid(self):
        """A static AVIF passes, like on upload"""
        self.assert_issue(self.save_image('a.avif', 'AVIF'), None)

    def test_unsupported_format(self):
        """A readable image in another format (GIF) is reported as invalid format"""
        self.assert_issue(self.save_image('a.gif', 'GIF'), 'invalid_format')

    def test_not_an_image(self):
        """A file PIL cannot identify is reported as corrupted"""
        self.assert_issue(self.write_bytes('a.jpg', 100), 'corrupted')

    def test_size_limit(self):
        """20MB pass the size check, one byte more is oversized"""
        self.assert_issue(self.write_bytes('limit.jpg', MAX_BYTES), 'corrupted')
        self.assert_issue(self.write_bytes('over.jpg', MAX_BYTES + 1), 'oversized')

    def test_no_file_name(self):
        """A record without a file name is reported as missing"""
        self.assert_issue(self.gallery_image(''), 'missing_file')

    def test_file_not_on_disk(self):
        """A file name that does not exist in the storage is reported as missing"""
        result = validate_gallery_image(self.gallery_image('gone.jpg'))

        self.assertEqual(result['issue_type'], 'missing_file')
        self.assertIn('File not found in storage', result['message'])


class ValidateGalleryImageWithoutPathTestCase(SimpleTestCase):
    """
    Tests validate_gallery_image with a storage that has no local paths
    """

    @override_settings(
        STORAGES={
            'default': {'BACKEND': 'wger.gallery.tests.test_helpers.NoPathStorage'},
            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
        }
    )
    def test_storage_without_path(self):
        """Files are read through the storage, an existing image is valid"""
        content = BytesIO()
        Image.new('RGB', (10, 10), 'red').save(content, 'JPEG')
        gallery_image = GalleryImage()
        gallery_image.image.name = default_storage.save('a.jpg', ContentFile(content.getvalue()))
        missing = GalleryImage()
        missing.image.name = 'gone.jpg'

        self.assertTrue(validate_gallery_image(gallery_image)['valid'])
        self.assertEqual(validate_gallery_image(missing)['issue_type'], 'missing_file')
