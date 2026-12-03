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

# ruff: noqa: F405, F403

# wger
from .ci import *

"""
Settings for the PostgreSQL CI job: like settings.ci, but on PostgreSQL and
with the real migrations, the connection comes from DATABASE_URL
"""

DATABASES = {
    'default': env.db_url('DATABASE_URL', default='postgres://wger:wger@localhost:5432/wger'),
}
