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

# Third Party
from easy_thumbnails.files import get_thumbnailer

# wger
from wger.core.thumbnails import (
    allowed_signatures,
    format_signature,
    is_allowed,
    parse_signature,
    prune_thumbnails,
    walk_storage,
)


STATICFILES = {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}
ALIASES = {
    '': {
        'small': {'size': (200, 200)},
        'cropped': {'size': (100, 100), 'quality': 90, 'crop': 'smart'},
        'plain_crop': {'size': (150, 150), 'crop': True},
    }
}


class FailingStorage(InMemoryStorage):
    """Storage whose size and delete calls fail"""

    def size(self, name):
        raise NotImplementedError

    def delete(self, name):
        raise OSError('read-only')


def storage_settings(backend: str = 'django.core.files.storage.InMemoryStorage'):
    return override_settings(
        STORAGES={'default': {'BACKEND': backend}, 'staticfiles': STATICFILES},
        THUMBNAIL_ALIASES=ALIASES,
    )


class ThumbnailSignatureTestCase(SimpleTestCase):
    """
    Tests parsing and matching thumbnail signatures
    """

    def test_parse_signature(self):
        """The size, quality and crop are read from the file name suffix"""
        cases = {
            'gallery/1/photo.jpg': None,
            'gallery/1/photo.jpg.200x200_q85.jpg': (200, 200, 85, None),
            'photo.png.200x200.png': (200, 200, None, None),
            'photo.jpg.100x100_q90_crop-smart.jpg': (100, 100, 90, 'smart'),
            'photo.jpg.150x150_q85_crop.jpg': (150, 150, 85, True),
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(parse_signature(name), expected)

    @override_settings(THUMBNAIL_ALIASES=ALIASES)
    def test_allowed_signatures(self):
        """Every alias gives one signature, quality defaults to 85"""
        self.assertEqual(
            allowed_signatures(),
            {(200, 200, 85, None), (100, 100, 90, 'smart'), (150, 150, 85, True)},
        )

    def test_is_allowed(self):
        """Size, crop and a given quality have to match an allowed signature"""
        allowed = {(200, 200, 85, None), (100, 100, 90, 'smart'), (150, 150, 85, True)}
        cases = {
            (200, 200, 85, None): True,
            (200, 200, None, None): True,
            (100, 100, 90, 'smart'): True,
            (200, 200, 90, None): False,
            (400, 400, 85, None): False,
            (200, 200, 85, 'smart'): False,
            (100, 100, 90, None): False,
            (150, 150, 85, True): True,
            (150, 150, 85, None): False,
            (200, 200, 85, True): False,
        }
        for sig, expected in cases.items():
            with self.subTest(sig=sig):
                self.assertEqual(is_allowed(sig, allowed), expected)

    def test_format_signature(self):
        """The crop is only shown when set"""
        self.assertEqual(format_signature((200, 200, 85, None)), '200x200_q85')
        self.assertEqual(format_signature((100, 100, 90, 'smart')), '100x100_q90_crop-smart')
        self.assertEqual(format_signature((150, 150, 85, True)), '150x150_q85_crop')


class PruneThumbnailsTestCase(SimpleTestCase):
    """
    Tests walking the storage and pruning stale thumbnails
    """

    files = {
        'gallery/1/photo.jpg': b'original',
        'gallery/1/photo.jpg.200x200_q85.jpg': b'kept',
        'gallery/1/photo.jpg.400x400_q85.jpg': b'stale',
        'ingredients/x.png.50x50.png': b'stale too',
    }

    def setUp(self):
        settings = storage_settings()
        settings.enable()
        self.addCleanup(settings.disable)
        for name, content in self.files.items():
            default_storage.save(name, ContentFile(content))

    def test_walk_storage(self):
        """All files below the path are listed, a missing path lists nothing"""
        self.assertEqual(set(walk_storage('')), set(self.files))
        self.assertEqual(set(walk_storage('ingredients')), {'ingredients/x.png.50x50.png'})
        self.assertEqual(list(walk_storage('missing')), [])

    def test_dry_run_keeps_all_files(self):
        """Without delete, stale thumbnails are counted but not removed"""
        result = prune_thumbnails('', delete=False)

        self.assertEqual(result.removed_count, 2)
        self.assertEqual(result.removed_bytes, len(b'stale') + len(b'stale too'))
        self.assertEqual(result.kept_count, 1)
        self.assertEqual(set(walk_storage('')), set(self.files))

    def test_delete_removes_only_stale_thumbnails(self):
        """With delete, originals and current thumbnails stay"""
        prune_thumbnails('', delete=True)

        self.assertEqual(
            set(walk_storage('')),
            {'gallery/1/photo.jpg', 'gallery/1/photo.jpg.200x200_q85.jpg'},
        )

    def test_thumbnails_of_configured_aliases_are_kept(self):
        """Thumbnails easy-thumbnails names for the configured aliases are never deleted"""
        thumbnailer = get_thumbnailer('gallery/2/photo.jpg')
        names = {thumbnailer.get_thumbnail_name(opts) for opts in ALIASES[''].values()}
        for name in names:
            default_storage.save(name, ContentFile(b'current'))

        result = prune_thumbnails('gallery/2', delete=True)

        self.assertEqual(result.removed_count, 0)
        self.assertEqual(result.kept_count, len(ALIASES['']))
        self.assertEqual(set(walk_storage('gallery/2')), names)

    def test_start_path(self):
        """Only files below the start path are pruned"""
        prune_thumbnails('ingredients', delete=True)

        self.assertTrue(default_storage.exists('gallery/1/photo.jpg.400x400_q85.jpg'))
        self.assertFalse(default_storage.exists('ingredients/x.png.50x50.png'))


@storage_settings('wger.core.tests.test_thumbnails.FailingStorage')
class PruneThumbnailsFailingStorageTestCase(SimpleTestCase):
    """
    Tests pruning on a storage whose size and delete calls fail
    """

    def test_failures_are_collected(self):
        """An unknown size counts as 0 and a failed delete is reported"""
        default_storage.save('photo.jpg.400x400_q85.jpg', ContentFile(b'stale'))

        result = prune_thumbnails('', delete=True)

        self.assertEqual(result.removed_count, 1)
        self.assertEqual(result.removed_bytes, 0)
        self.assertEqual([name for name, _ in result.failed], ['photo.jpg.400x400_q85.jpg'])
