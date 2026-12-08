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
from django.core.exceptions import ValidationError
from django.core.files import File

# wger
from wger.utils.images import validate_image_static_no_animation


def validate_gallery_image(gallery_image) -> dict:
    """
    Validate a single gallery image with the rules of the upload

    The issue type is the code of the upload's validation error.
    """
    if not gallery_image.image or not gallery_image.image.name:
        return {
            'valid': False,
            'issue_type': 'missing_file',
            'message': 'No image file associated with this record',
        }

    # Use the storage API, a remote storage (S3) has no local path
    storage = gallery_image.image.storage
    name = gallery_image.image.name
    try:
        if not storage.exists(name):
            return {
                'valid': False,
                'issue_type': 'missing_file',
                'message': f'File not found in storage: {name}',
            }
    except Exception as e:
        return {
            'valid': False,
            'issue_type': 'missing_file',
            'message': f'Cannot access file: {str(e)}',
        }

    try:
        with storage.open(name, 'rb') as f:
            validate_image_static_no_animation(File(f, name))
    except ValidationError as e:
        return {'valid': False, 'issue_type': e.code, 'message': e.message}
    except Exception as e:
        return {
            'valid': False,
            'issue_type': 'corrupted',
            'message': f'Cannot open image: {str(e)}',
        }

    return {'valid': True, 'issue_type': None, 'message': 'Valid image'}
