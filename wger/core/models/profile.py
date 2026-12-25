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
import decimal
from functools import lru_cache
from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError,
    available_timezones,
)

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import IntegerField
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# Third Party
from allauth.account.models import EmailAddress

# wger
from wger.gym.models import Gym
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.utils.constants import TWOPLACES
from wger.utils.units import (
    AbstractHeight,
    AbstractWeight,
)

# Local
from .language import Language


def birthdate_validator(birthdate):
    """
    Checks to see if entered birthdate (datetime.date object) is
    between 10 and 100 years of age.
    """
    # Tuples instead of dates: the 10th or 100th birthday of a February 29 doesn't exist
    today = datetime.date.today()
    oldest = (today.year - 100, today.month, today.day)
    youngest = (today.year - 10, today.month, today.day)
    if not oldest <= (birthdate.year, birthdate.month, birthdate.day) <= youngest:
        raise ValidationError(
            _('%(birthdate)s is not a valid birthdate'),
            params={'birthdate': birthdate},
        )


@lru_cache(maxsize=1)
def available_timezone_names() -> frozenset[str]:
    """
    The IANA names, cached: available_timezones() rescans the tzdata on every call
    """
    return frozenset(available_timezones())


def validate_timezone(value: str) -> None:
    """
    Validates that the given string is a real IANA timezone name.

    An empty value is allowed and means that no client has reported one.
    """
    if value and value not in available_timezone_names():
        raise ValidationError(f'"{value}" is not a valid IANA timezone name')


class UserProfile(models.Model):
    GENDER_MALE = '1'
    GENDER_FEMALE = '2'
    GENDER = (
        (GENDER_MALE, _('Male')),
        (GENDER_FEMALE, _('Female')),
    )

    INTENSITY_LOW = '1'
    INTENSITY_MEDIUM = '2'
    INTENSITY_HIGH = '3'
    INTENSITY = (
        (INTENSITY_LOW, _('Low')),
        (INTENSITY_MEDIUM, _('Medium')),
        (INTENSITY_HIGH, _('High')),
    )

    UNITS_KG = 'kg'
    UNITS_LB = 'lb'
    UNITS = (
        (UNITS_KG, _('Metric (kilogram)')),
        (UNITS_LB, _('Imperial (pound)')),
    )

    user = models.OneToOneField(
        User,
        editable=False,
        on_delete=models.CASCADE,
    )
    """
    The user
    """

    gym = models.ForeignKey(
        Gym,
        editable=False,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    """
    The gym this user belongs to, if any
    """

    is_temporary = models.BooleanField(default=False, editable=False)
    """
    Flag to mark a temporary user (demo account)
    """

    #
    # User preferences
    #

    workout_reminder_active = models.BooleanField(
        verbose_name=_('Activate workout reminders'),
        help_text=_(
            'Check to activate automatic '
            'reminders for workouts. You need '
            'to provide a valid email for this '
            'to work.'
        ),
        default=False,
    )

    workout_reminder = IntegerField(
        verbose_name=_('Remind before expiration'),
        help_text=_('The number of days you want to be reminded before a workout expires.'),
        default=14,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )

    workout_duration = IntegerField(
        verbose_name=_('Default duration of workouts'),
        help_text=_(
            'Default duration in weeks of workouts not '
            'in a schedule. Used for email workout '
            'reminders.'
        ),
        default=12,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )

    last_workout_notification = models.DateField(editable=False, blank=False, null=True)
    """
    The last time the user got a workout reminder email

    This is needed e.g. to check daily per cron for old workouts but only
    send users an email once per week
    """

    notification_language = models.ForeignKey(
        Language,
        verbose_name=_('Notification language'),
        help_text=_(
            'Language to use when sending you email '
            'notifications, e.g. email reminders for '
            'workouts. This does not affect the '
            'language used on the website.'
        ),
        default=2,
        on_delete=models.CASCADE,
    )

    weight_rounding = models.DecimalField(
        default=None,
        null=True,
        max_digits=4,
        decimal_places=2,
    )
    """
    Default rounding for weight
    """

    repetitions_rounding = models.DecimalField(
        default=None,
        null=True,
        max_digits=4,
        decimal_places=2,
    )
    """
    Default rounding for repetitions
    """

    #
    # User statistics
    #
    age = IntegerField(
        verbose_name=_('Age'),
        blank=False,
        null=True,
        validators=[MinValueValidator(10), MaxValueValidator(100)],
    )
    """The user's age"""

    birthdate = models.DateField(
        verbose_name=_('Date of Birth'),
        blank=True,
        null=True,
        validators=[birthdate_validator],
    )
    """The user's date of birth"""

    height = IntegerField(
        verbose_name=_('Height (cm)'),
        blank=True,
        validators=[MinValueValidator(140), MaxValueValidator(230)],
        null=True,
    )
    """The user's height"""

    gender = models.CharField(
        max_length=1,
        choices=GENDER,
        default=GENDER_MALE,
        blank=False,
        null=True,
    )
    """Gender"""

    sleep_hours = IntegerField(
        verbose_name=_('Hours of sleep'),
        help_text=_('The average hours of sleep per day'),
        default=7,
        blank=False,
        null=True,
        validators=[MinValueValidator(4), MaxValueValidator(10)],
    )
    """The average hours of sleep per day"""

    work_hours = IntegerField(
        verbose_name=_('Work'),
        help_text=_('Average hours per day'),
        default=8,
        blank=False,
        null=True,
        validators=[MinValueValidator(1), MaxValueValidator(15)],
    )
    """The average hours at work per day"""

    work_intensity = models.CharField(
        verbose_name=_('Physical intensity'),
        help_text=_('Approximately'),
        max_length=1,
        choices=INTENSITY,
        default=INTENSITY_LOW,
        blank=False,
        null=True,
    )
    """Physical intensity of work"""

    sport_hours = IntegerField(
        verbose_name=_('Sport'),
        help_text=_('Average hours per week'),
        default=3,
        blank=False,
        null=True,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )
    """The average hours performing sports per week"""

    sport_intensity = models.CharField(
        verbose_name=_('Physical intensity'),
        help_text=_('Approximately'),
        max_length=1,
        choices=INTENSITY,
        default=INTENSITY_MEDIUM,
        blank=False,
        null=True,
    )
    """Physical intensity of sport activities"""

    freetime_hours = IntegerField(
        verbose_name=_('Free time'),
        help_text=_('Average hours per day'),
        default=8,
        blank=False,
        null=True,
        validators=[MinValueValidator(1), MaxValueValidator(15)],
    )
    """The average hours of free time per day"""

    freetime_intensity = models.CharField(
        verbose_name=_('Physical intensity'),
        help_text=_('Approximately'),
        max_length=1,
        choices=INTENSITY,
        default=INTENSITY_LOW,
        blank=False,
        null=True,
    )
    """Physical intensity during free time"""

    calories = IntegerField(
        verbose_name=_('Total daily calories'),
        help_text=_('Total caloric intake, including e.g. any surplus'),
        default=2500,
        blank=False,
        null=True,
        validators=[MinValueValidator(1500), MaxValueValidator(5000)],
    )
    """Basic caloric intake based on physical activity"""

    #
    # Others
    #
    weight_unit = models.CharField(
        verbose_name=_('Weight unit'),
        max_length=2,
        choices=UNITS,
        default=UNITS_KG,
    )
    """Preferred weight unit"""

    num_days_weight_reminder = models.IntegerField(
        verbose_name=_('Automatic reminders for weight entries'),
        help_text=_('Number of days after the last weight entry (enter 0 to deactivate)'),
        validators=[MinValueValidator(0), MaxValueValidator(30)],
        default=0,
    )
    """Number of Days for email weight reminder"""

    time_zone = models.CharField(
        verbose_name='Timezone',
        max_length=50,
        blank=True,
        default='',
        validators=[validate_timezone],
        help_text='IANA timezone name, e.g. "Europe/Berlin". Empty means no '
        'client has reported one and the instance timezone is used.',
    )
    """
    IANA timezone name (e.g. "Europe/Berlin") used to compute what calendar day
    a workout session, log, or other "local" event counts for.

    Empty means no client has reported one. That is not the same as the instance
    timezone: features that would rather say nothing than say something wrong
    check for it, see the time trophies.
    """

    #
    # API
    #
    added_by = models.ForeignKey(
        User,
        editable=False,
        null=True,
        related_name='added_by',
        on_delete=models.CASCADE,
    )
    """User that originally registered this user via REST API"""

    can_add_user = models.BooleanField(default=False, editable=False)
    """
    Flag to indicate whether the (app) user can register other users on his
    behalf over the REST API
    """

    trophies_enabled = models.BooleanField(
        default=True,
        verbose_name=_('Enable trophies'),
        help_text=_('Enable or disable the trophy system for this user'),
    )
    """Flag to enable or disable trophies for this user"""

    @property
    def get_allauth_email(self) -> EmailAddress | None:
        try:
            return EmailAddress.objects.get_for_user(user=self.user, email=self.user.email)
        except EmailAddress.DoesNotExist:
            return None

    @property
    def is_verified(self) -> bool:
        email_obj = self.get_allauth_email
        return email_obj is not None and email_obj.verified

    @property
    def is_trustworthy(self) -> bool:
        """
        Flag indicating whether the user "is trustworthy" and can submit or edit exercises

        At the moment the criteria are:
        - the account has existed for 3 weeks
        - the email address has been verified
        """

        # Superusers are always trustworthy
        if self.user.is_superuser:
            return True

        # Temporary users are never trustworthy
        if self.is_temporary:
            return False

        days_since_joined = datetime.date.today() - self.user.date_joined.date()
        minimum_account_age = settings.WGER_SETTINGS['MIN_ACCOUNT_AGE_TO_TRUST']
        return days_since_joined.days > minimum_account_age and self.is_verified

    @property
    def weight(self):
        """
        Returns the last weight entry, done here to make the behaviour
        more consistent with the other settings (age, height, etc.)
        """
        try:
            entry = Measurement.body_weight_for(self.user).latest('date')
            weight = entry.value_in(self.weight_unit)
        except Measurement.DoesNotExist:
            weight = 0
        return weight

    @property
    def address(self):
        """
        Return the address as saved in the current contract (user's gym)
        """
        out = {
            'zip_code': '',
            'city': '',
            'street': '',
            'phone': '',
        }
        if self.user.contract_member.exists():
            last_contract = self.user.contract_member.last()
            out['zip_code'] = last_contract.zip_code
            out['city'] = last_contract.city
            out['street'] = last_contract.street
            out['phone'] = last_contract.phone

        return out

    def clean(self):
        """
        Make sure the total amount of hours is 24
        """
        if (self.sleep_hours and self.freetime_hours and self.work_hours) and (
            self.sleep_hours + self.freetime_hours + self.work_hours
        ) > 24:
            raise ValidationError(_('The sum of all hours has to be 24'))

    def __str__(self):
        """
        Return a more human-readable representation
        """
        return f'Profile for user {self.user}'

    @property
    def use_metric(self):
        """
        Simple helper that checks whether the user uses metric units or not
        :return: Boolean
        """
        return self.weight_unit == 'kg'

    @property
    def zone_info(self) -> ZoneInfo:
        """
        The user's timezone, falling back to the instance one

        This is the only place the fallback is spelled out. Use
        ``time_zone`` itself to tell a reported zone from an assumed one.
        """
        if not self.time_zone:
            return timezone.get_default_timezone()

        try:
            return ZoneInfo(self.time_zone)
        except (ZoneInfoNotFoundError, ValueError):
            return timezone.get_default_timezone()

    def calculate_bmi(self):
        """
        Calculates the user's BMI

        Formula: weight/height^2
        - weight in kg
        - height in m
        """

        # If not all the data is available, return 0, otherwise the result
        # of the calculation below breaks django's template filters
        if not self.weight or not self.height:
            return 0

        weight = self.weight if self.use_metric else AbstractWeight(self.weight, 'lb').kg
        height = self.height if self.use_metric else AbstractHeight(self.height, 'inches').inches
        return weight / pow(height / decimal.Decimal(100), 2)

    def calculate_basal_metabolic_rate(self, formula=1):
        """
        Calculates the basal metabolic rate.

        Currently only the Mifflin-St.Jeor formula is supported
        """
        factor = 5 if self.gender == self.GENDER_MALE else -161
        weight = self.weight if self.use_metric else AbstractWeight(self.weight, 'lb').kg

        try:
            rate = (
                (10 * weight)  # in kg
                + (decimal.Decimal(6.25) * self.height)  # in cm
                - (5 * self.age)  # in years
                + factor
            )
        # Any of the entries is missing
        except TypeError:
            rate = 0

        return decimal.Decimal(str(rate)).quantize(TWOPLACES)

    def calculate_activities(self):
        """
        Calculates the calories needed by additional physical activities

        Factors taken from
        * https://en.wikipedia.org/wiki/Physical_activity_level
        * http://www.fao.org/docrep/007/y5686e/y5686e07.htm
        """
        # Sleep
        sleep = self.sleep_hours * 0.95

        # Work
        if self.work_intensity == self.INTENSITY_LOW:
            work_factor = 1.5
        elif self.work_intensity == self.INTENSITY_MEDIUM:
            work_factor = 1.8
        else:
            work_factor = 2.2
        work = self.work_hours * work_factor

        # Sport (entered in hours/week, so we must divide)
        if self.sport_intensity == self.INTENSITY_LOW:
            sport_factor = 4
        elif self.sport_intensity == self.INTENSITY_MEDIUM:
            sport_factor = 6
        else:
            sport_factor = 10
        sport = (self.sport_hours / 7.0) * sport_factor

        # Free time
        if self.freetime_intensity == self.INTENSITY_LOW:
            freetime_factor = 1.3
        elif self.freetime_intensity == self.INTENSITY_MEDIUM:
            freetime_factor = 1.9
        else:
            freetime_factor = 2.4
        freetime = self.freetime_hours * freetime_factor

        # Total
        total = (sleep + work + sport + freetime) / 24.0
        return decimal.Decimal(str(total)).quantize(TWOPLACES)

    def user_bodyweight(self, weight):
        """
        Create a new weight entry and return it
        """
        category = Category.get_or_create_body_weight(self.user, unit=self.weight_unit)
        entry = Measurement(
            category=category,
            value=weight,
            date=timezone.now(),
            extra_data={'unit': self.weight_unit},
        )
        entry.save()

        return entry

    def get_owner_object(self):
        """
        Returns the object that has owner information
        """
        return self
