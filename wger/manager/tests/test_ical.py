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
import datetime

# Django
from django.urls import reverse

# Third Party
from icalendar import Calendar

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.manager.models import Routine


class WorkoutICalExportTestCase(WgerTestCase):
    """
    Tests exporting the ical file for a workout
    """

    def export_ical(self, fail=False):
        """
        Helper function
        """

        response = self.client.get(reverse('manager:routine:ical', kwargs={'pk': 3}))

        if fail:
            self.assertIn(response.status_code, (403, 404))
        else:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'text/calendar')

            # Approximate size
            self.assertGreater(len(response.content), 50)
            self.assertLess(len(response.content), 620)

    def test_export_ical_anonymous(self):
        """
        Tests exporting a workout as an ical file as an anonymous user
        """

        self.export_ical(fail=True)

    def test_export_ical_owner(self):
        """
        Tests exporting a workout as an ical file as the owner user
        """

        self.user_login('test')
        self.export_ical(fail=False)

    def test_export_ical_other(self):
        """
        Tests exporting a workout as an ical file as a logged user not owning the data
        """

        self.user_login('admin')
        self.export_ical(fail=True)


class WorkoutICalContentTestCase(WgerTestCase):
    """
    Tests the content of the exported calendar
    """

    def get_calendar(self) -> Calendar:
        """
        Exports the routine and parses the result
        """
        self.user_login('admin')
        response = self.client.get(reverse('manager:routine:ical', kwargs={'pk': 1}))
        self.assertEqual(response.status_code, 200)
        return Calendar.from_ical(response.content)

    def test_calendar_version(self):
        """
        The version is the one of the iCalendar format
        """
        self.assertEqual(self.get_calendar()['version'], '2.0')

    def test_events(self):
        """
        There is one all-day event with all required properties per training day
        """
        events = self.get_calendar().walk('VEVENT')
        dates = [day.date for day in Routine.objects.get(pk=1).date_sequence if day.day]

        self.assertGreater(len(dates), 1)
        self.assertEqual([event.decoded('dtstart') for event in events], dates)
        for event in events:
            self.assertIn('dtstamp', event)
            self.assertEqual(event.duration, datetime.timedelta(days=1))

    def test_uids(self):
        """
        Every event has its own UID, which stays the same in the next export
        """
        uids = [event['uid'] for event in self.get_calendar().walk('VEVENT')]

        self.assertEqual(len(uids), len(set(uids)))
        self.assertEqual(uids, [event['uid'] for event in self.get_calendar().walk('VEVENT')])
