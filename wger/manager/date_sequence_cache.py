#  This file is part of wger Workout Manager <https://github.com/wger-project>.
#  Copyright (C) 2013 - 2021 wger Team
#
#  wger Workout Manager is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Affero General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  wger Workout Manager is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Affero General Public License for more details.
#
#  You should have received a copy of the GNU Affero General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.

# Standard Library
import datetime
from dataclasses import dataclass
from typing import Self

# Django
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone


@dataclass(frozen=True)
class DateSequenceCache[T]:
    """The projection and, for log-gated days, its absolute local-midnight deadline."""

    value: T
    expires_at: datetime.datetime | None = None

    @classmethod
    def get(cls, key: str) -> Self | None:
        snapshot = cache.get(key)
        if isinstance(snapshot, cls) and (
            snapshot.expires_at is None or timezone.now() < snapshot.expires_at
        ):
            return snapshot
        return None

    def store(self, key: str):
        timeout = settings.WGER_SETTINGS['ROUTINE_CACHE_TTL']
        if self.expires_at is not None:
            timeout = min(timeout, int((self.expires_at - timezone.now()).total_seconds()))

        # A cache write late in the final fractional second must not outlive midnight.
        if timeout > 0:
            cache.set(key, self, timeout)
