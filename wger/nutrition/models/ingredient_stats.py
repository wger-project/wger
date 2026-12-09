#  This file is part of wger Workout Manager <https://github.com/wger-project>.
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

# Django
from django.db import models

# Local
from .ingredient import Ingredient


class IngredientStats(models.Model):
    """
    Precomputed usage statistics of an ingredient, used to rank search results

    Rows are written by a periodic task, only for ingredients used by at least two
    users. An ingredient without a row has a score of 0.
    """

    ingredient = models.OneToOneField(
        Ingredient,
        primary_key=True,
        on_delete=models.CASCADE,
        related_name='stats',
    )

    user_count = models.PositiveIntegerField(default=0)
    """Number of distinct users who logged this ingredient or have it in a nutrition plan"""

    weighted_users = models.FloatField(default=0)
    """The same users, each weighted by how recently they used the ingredient"""

    has_image = models.BooleanField(default=False)
    """Whether the ingredient has an image"""

    has_units = models.BooleanField(default=False)
    """Whether the ingredient has at least one weight unit besides grams"""

    score = models.FloatField(default=0)
    """Ranking score computed from the columns above, higher ranks first"""

    last_update = models.DateTimeField(auto_now=True)
    """When these stats were last computed"""

    def __str__(self):
        return f'Stats for ingredient {self.ingredient_id}'

    def get_owner_object(self):
        """
        Stats are global, they have no owner
        """
        return None
