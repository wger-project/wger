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
import re
from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Iterator,
    Optional,
)

# Django
from django.conf import settings
from django.core.files.storage import default_storage


# (width, height, quality, crop), crop is None, True for a plain crop or the crop method
ThumbnailSignature = tuple[int, int, int | None, bool | str | None]


# easy-thumbnails default filename pattern:
#   <original>.<W>x<H>_q<Q>[_crop-<method>].<ext>
# We match the suffix portion that easy-thumbnails appends.
THUMBNAIL_SUFFIX_RE = re.compile(
    r'\.(?P<width>\d+)x(?P<height>\d+)'
    r'(?:_q(?P<quality>\d+))?'
    r'(?:(?P<crop_flag>_crop)(?:-(?P<crop>[\w-]+))?)?'
    r'\.[A-Za-z0-9]+$'
)


@dataclass
class PruneResult:
    removed_count: int = 0
    removed_bytes: int = 0
    kept_count: int = 0
    failed: list[tuple[str, OSError]] = field(default_factory=list)


def walk_storage(path: str) -> Iterator[str]:
    """
    Yield every file under `path` in the default storage backend.

    Uses Django's storage API (`listdir`) so it works with any backend
    """
    try:
        dirs, files = default_storage.listdir(path)
    except (FileNotFoundError, OSError):
        return

    for f in files:
        yield f'{path}/{f}' if path else f
    for d in dirs:
        sub = f'{path}/{d}' if path else d
        yield from walk_storage(sub)


def allowed_signatures() -> set[ThumbnailSignature]:
    """
    Build the set of (width, height, quality, crop) tuples produced by the
    currently configured aliases. `quality` defaults to 85 in
    easy-thumbnails; `crop` is None unless explicitly set, `crop=True` is
    written as a plain `_crop` into the file name.
    """
    allowed = set()
    for alias_opts in settings.THUMBNAIL_ALIASES.get('', {}).values():
        width, height = alias_opts['size']
        quality = alias_opts.get('quality', 85)
        crop = alias_opts.get('crop')
        crop_key = True if crop is True else str(crop) if crop else None
        allowed.add((width, height, quality, crop_key))
    return allowed


def parse_signature(name: str) -> Optional[ThumbnailSignature]:
    """Signature of a thumbnail file name, None for an original"""
    base = name.rsplit('/', 1)[-1]
    match = THUMBNAIL_SUFFIX_RE.search(base)
    if not match:
        return None

    return (
        int(match.group('width')),
        int(match.group('height')),
        int(match.group('quality')) if match.group('quality') else None,
        match.group('crop') or (True if match.group('crop_flag') else None),
    )


def is_allowed(sig: ThumbnailSignature, allowed: set[ThumbnailSignature]) -> bool:
    width, height, quality, crop = sig
    for aw, ah, aq, ac in allowed:
        if (width, height) != (aw, ah):
            continue
        if crop != ac:
            continue
        # Older thumbnails may lack the _q<N> token; be lenient.
        if quality is not None and quality != aq:
            continue
        return True
    return False


def format_signature(sig: ThumbnailSignature) -> str:
    w, h, q, c = sig
    s = f'{w}x{h}_q{q}'
    if c is True:
        s += '_crop'
    elif c:
        s += f'_crop-{c}'
    return s


def prune_thumbnails(start_path: str, delete: bool) -> PruneResult:
    """
    Find thumbnails under `start_path` that no configured alias produces and
    delete them if `delete` is set. Originals are never touched.
    """
    allowed = allowed_signatures()
    result = PruneResult()

    for full_name in walk_storage(start_path):
        sig = parse_signature(full_name)
        if sig is None:
            continue

        if is_allowed(sig, allowed):
            result.kept_count += 1
            continue

        try:
            size = default_storage.size(full_name)
        except (OSError, NotImplementedError):
            size = 0

        result.removed_count += 1
        result.removed_bytes += size

        if delete:
            try:
                default_storage.delete(full_name)
            except OSError as exc:
                result.failed.append((full_name, exc))

    return result
