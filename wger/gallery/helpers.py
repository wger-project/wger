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

# Third Party
from PIL import (
    Image,
    UnidentifiedImageError,
)


def validate_gallery_image(gallery_image) -> dict:
    """
    Validate a single gallery image against the validation rules
    """
    # Check if file exists
    if not gallery_image.image or not gallery_image.image.name:
        return {
            'valid': False,
            'issue_type': 'missing_file',
            'message': 'No image file associated with this record',
        }

    # Check if file exists on disk
    try:
        file_path = gallery_image.image.path
        if not os.path.exists(file_path):
            return {
                'valid': False,
                'issue_type': 'missing_file',
                'message': f'File not found on disk: {file_path}',
            }
    except Exception as e:
        return {
            'valid': False,
            'issue_type': 'missing_file',
            'message': f'Cannot access file: {str(e)}',
        }

    # File size check (20MB max)
    MAX_FILE_SIZE_MB = 20
    try:
        file_size = os.path.getsize(file_path)
        if file_size > 1024 * 1024 * MAX_FILE_SIZE_MB:
            return {
                'valid': False,
                'issue_type': 'oversized',
                'message': (
                    f'File too large: {file_size / (1024 * 1024):.1f}MB (max {MAX_FILE_SIZE_MB}MB)'
                ),
            }
    except Exception as e:
        return {
            'valid': False,
            'issue_type': 'corrupted',
            'message': f'Cannot determine file size: {str(e)}',
        }

    # Try opening the file with PIL
    try:
        with open(file_path, 'rb') as f:
            img = Image.open(f)
            img_format = img.format.lower() if img.format else 'unknown'
    except UnidentifiedImageError:
        return {
            'valid': False,
            'issue_type': 'corrupted',
            'message': 'File is not a valid image',
        }
    except Exception as e:
        return {
            'valid': False,
            'issue_type': 'corrupted',
            'message': f'Cannot open image: {str(e)}',
        }

    # Supported types
    allowed_formats = {'jpeg', 'jpg', 'png', 'webp'}
    if img_format not in allowed_formats:
        return {
            'valid': False,
            'issue_type': 'invalid_format',
            'message': (
                f'Unsupported format: {img_format} (allowed: {", ".join(allowed_formats)})'
            ),
        }

    # Check for animation
    if img_format == 'webp' and getattr(img, 'is_animated', False):
        return {
            'valid': False,
            'issue_type': 'animated',
            'message': 'Animated images are not supported',
        }

    return {'valid': True, 'issue_type': None, 'message': 'Valid image'}
