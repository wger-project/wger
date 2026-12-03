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
import decimal

# Django
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils.dateparse import (
    parse_date,
    parse_datetime,
)

# Third Party
from rest_framework import status
from rest_framework.test import APITestCase

# wger
from wger.core.tests.base_testcase import (
    BaseTestCase,
    get_field_snapshot,
)


def as_datetime(value) -> datetime.datetime | None:
    """Returns the value as datetime if it is one or a string with a date and a time"""
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, str) and 'T' in value:
        return parse_datetime(value)
    return None


def api_values_equal(sent, stored) -> bool:
    """Whether a value sent to the API and the value it returns mean the same"""
    if isinstance(sent, (list, tuple)) or isinstance(stored, (list, tuple)):
        return sorted(map(str, sent)) == sorted(map(str, stored))
    if isinstance(sent, bool) or isinstance(stored, bool):
        return str(sent).lower() == str(stored).lower()

    # A date sent to a DateTimeField comes back as midnight in the owner's time zone
    sent_date = sent if type(sent) is datetime.date else parse_date(str(sent))
    stored_datetime = as_datetime(stored)
    if sent_date is not None and stored_datetime is not None:
        return stored_datetime.date() == sent_date

    sent_datetime = as_datetime(sent)
    if sent_datetime is not None and stored_datetime is not None:
        return sent_datetime == stored_datetime

    try:
        return decimal.Decimal(str(sent)) == decimal.Decimal(str(stored))
    except decimal.InvalidOperation:
        return str(sent) == str(stored)


class ApiBaseTestCase(APITestCase):
    api_version = 'v2'
    """
    The current API version to test
    """

    resource = None
    """
    The current resource to be tested (Model class)
    """

    pk = None
    """
    The pk of the detail view to test
    """

    private_resource = True
    """
    A flag indicating whether the resource can be updated (POST, PATCH)
    by the owning user (workout, etc.)
    """

    user_access = 'test'
    """
    Owner user authorized to change the data (workout, etc.)
    """

    user_fail = 'admin'
    """
    A different user
    """

    data = {}
    """
    Dictionary with the data used for testing
    """

    special_endpoints = ()
    """
    A list of special endpoints to check, e.g. the canonical representation of
    a workout.
    """

    overview_cached = False
    """
    A flag indicating whether the overview resource is cached
    """

    protected_resource = False
    """
    A flag indicating whether the resource is protected where only certain users can alter
    """

    def get_resource_name(self):
        """
        Returns the name of the resource. The default is the name of the model
        class used in lower letters
        """
        if not self.resource:
            return ''

        return self.resource.__name__.lower()

    @property
    def url(self):
        """
        Return the URL to use for testing
        """
        return f'/api/{self.api_version}/{self.get_resource_name()}/'

    @property
    def url_detail(self):
        """
        Return the detail URL to use for testing
        """
        return f'{self.url}{self.pk}/'

    def authenticate(self, username=None):
        """
        Authenticates a user
        """
        if not username:
            username = self.user_access
        user_obj = User.objects.get(username=username)

        self.client.force_authenticate(user=user_obj)

    def get_detail_snapshot(self) -> dict:
        """Returns the stored field values of the object of the detail view"""
        return get_field_snapshot(self.resource.objects.get(pk=self.pk))

    def assert_data_stored(self, data_before: dict | None = None):
        """
        Reads the detail view as the owner and checks that it shows the values of `data`

        With `data_before`, the detail view before the write, it also checks that at least
        one value in `data` differs from the old one, otherwise the check would prove nothing.
        """
        if data_before is not None:
            self.assertTrue(
                any(not api_values_equal(v, data_before[k]) for k, v in self.data.items()),
                'test data equals the stored values',
            )

        self.authenticate()
        response = self.client.get(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for key, value in self.data.items():
            self.assertTrue(
                api_values_equal(value, response.data[key]),
                f'{key}: sent {value!r}, stored {response.data[key]!r}',
            )


class ApiGetTestCase:
    """
    Base test case for testing GET access to the API
    """

    def test_get_detail(self):
        """
        Tests accessing the detail view of a resource

        """
        if self.resource is None:
            return

        if self.private_resource:
            response = self.client.get(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Logged in owner user
            self.authenticate()
            response = self.client.get(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_200_OK)

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.get(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        else:
            response = self.client.get(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_get_overview(self):
        """
        Test accessing the overview view of a resource
        """
        if self.resource is None:
            return

        if self.private_resource:
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Logged in owner user, only gets own objects
            self.authenticate()
            response = self.client.get(self.url, {'limit': 999})
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            ids = self.get_overview_ids(response)
            objects = self.resource.objects.filter(pk__in=ids)
            self.assertEqual(objects.count(), len(ids))
            owner = User.objects.get(username=self.user_access)
            owner_ids = set()
            for obj in objects:
                if self.is_shared_object(obj):
                    continue
                self.assertEqual(obj.get_owner_object().user, owner)
                owner_ids.add(str(obj.pk))
            self.assertTrue(owner_ids)

            # Different logged in user, gets none of them
            self.authenticate(self.user_fail)
            response = self.client.get(self.url, {'limit': 999})
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertFalse(owner_ids & self.get_overview_ids(response))

        else:
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)

    def is_shared_object(self, obj) -> bool:
        """Whether the overview shows this object to every user by design, e.g. public templates"""
        return False

    @staticmethod
    def get_overview_ids(response) -> set:
        """Returns the IDs of the objects in an overview response, as strings"""
        results = response.data
        if isinstance(results, dict):
            results = results['results']
        return {str(item['id']) for item in results}

    def test_get_overview_is_cached(self):
        """
        Test that accessing the overview of a cached resource results in fewer
        database queries on the second request.
        """
        if self.resource is None:
            return

        if not self.overview_cached:
            return

        # First request: populate the cache
        cache.clear()
        self.test_get_overview()

        # Second request: should be served from cache
        # Only session-related queries may still occur, but no queries for the actual resource
        with CaptureQueriesContext(connection) as context:
            self.client.get(self.url)

        resource_queries = [
            q
            for q in context.captured_queries
            if 'django_session' not in q['sql']
            and 'SAVEPOINT' not in q['sql']
            and 'RELEASE' not in q['sql']
        ]
        self.assertEqual(
            len(resource_queries),
            0,
            f'Expected no resource queries on cached request, got: {resource_queries}',
        )

    def test_special_endpoints(self):
        """
        Test accessing any special endpoint the resource could have
        """
        if self.resource is None:
            return

        for endpoint in self.special_endpoints:
            url = self.url_detail + endpoint + '/'

            # Anonymous user
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                status.HTTP_403_FORBIDDEN,
                f'URL {url} should return a 403 status code',
            )

            # Logged in owner user
            self.authenticate()
            response = self.client.get(url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)

            # Different logged-in user
            self.authenticate(self.user_fail)
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                status.HTTP_404_NOT_FOUND,
                f'URL {url} should return a 404 status code',
            )


class ApiPostTestCase:
    """
    Base test case for testing POST access to the API
    """

    def test_post_detail(self):
        """
        POSTing to a detail view is not allowed
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.post(self.url_detail, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Authorized user (owner)
            self.authenticate()
            response = self.client.post(self.url_detail, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.post(self.url_detail, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        else:
            # Anonymous user
            response = self.client.post(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Authorized user (owner)
            self.authenticate()
            response = self.client.post(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.post(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

    def test_post(self):
        """
        Tests POSTing (adding) a new object
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.post(self.url, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Authorized user (owner)
            self.authenticate()
            count_before = self.resource.objects.all().count()
            response = self.client.post(self.url, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            count_after = self.resource.objects.all().count()
            self.assertEqual(count_before + 1, count_after)

            # Different logged in user.
            #
            # Whether this succeeds depends on the resource: if the data
            # references objects of the other user, it is rejected. What must
            # hold for all of them is that the new object never ends up in
            # somebody else's account.
            self.authenticate(self.user_fail)
            count_before = self.resource.objects.all().count()
            response = self.client.post(self.url, data=self.data)
            count_after = self.resource.objects.all().count()

            if response.status_code == status.HTTP_201_CREATED:
                self.assertEqual(count_before + 1, count_after)
                created = self.resource.objects.get(pk=response.data['id'])
                self.assertEqual(created.get_owner_object().user.username, self.user_fail)
            else:
                self.assertIn(
                    response.status_code,
                    (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN),
                )
                self.assertEqual(count_before, count_after)

        else:
            # Anonymous user
            response = self.client.post(self.url, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Logged in user
            self.authenticate()
            response = self.client.post(self.url, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.post(self.url, data=self.data)
            if self.protected_resource:
                self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))
            else:
                self.assertIn(
                    response.status_code,
                    (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
                )

    def test_post_special_endpoints(self):
        """
        Tests that it's not possible to POST to the special endpoints
        """
        for endpoint in self.special_endpoints:
            url = self.url_detail + endpoint + '/'

            # Anonymous user
            response = self.client.post(url, self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_403_FORBIDDEN, status.HTTP_405_METHOD_NOT_ALLOWED),
            )

            # Logged in owner user
            self.authenticate()
            response = self.client.post(url, self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.post(url, self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ApiPatchTestCase:
    """
    Base test case for testing PATCH access to the API
    """

    def test_patch_detail(self):
        """
        Test PATCHING a detail view
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.patch(self.url_detail, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Authorized user (owner)
            self.authenticate()
            data_before = self.client.get(self.url_detail).data
            response = self.client.patch(self.url_detail, data=self.data)
            self.assertIn(response.status_code, (status.HTTP_201_CREATED, status.HTTP_200_OK))
            self.assert_data_stored(data_before)

            # Try updating each of the object's values
            for key in self.data:
                response = self.client.patch(self.url_detail, data={key: self.data[key]})
                self.assertEqual(response.status_code, status.HTTP_200_OK)

            # Different logged in user, the object stays unchanged
            snapshot = self.get_detail_snapshot()
            self.authenticate(self.user_fail)
            response = self.client.patch(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
            )
            self.assertEqual(self.get_detail_snapshot(), snapshot)
        else:
            # Anonymous user
            response = self.client.patch(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Authorized user (owner)
            self.authenticate()
            response = self.client.patch(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.patch(self.url_detail, data=self.data)
            if self.protected_resource:
                self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))
            else:
                self.assertIn(
                    response.status_code,
                    (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
                )

    def test_patch(self):
        """
        PATCHING to the overview is not allowed
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.patch(self.url, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        else:
            # Anonymous user
            response = self.client.patch(self.url, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

        # Logged in user
        self.authenticate()
        response = self.client.patch(self.url, data=self.data)
        self.assertIn(
            response.status_code, (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN)
        )

        # Different logged in user
        self.authenticate(self.user_fail)
        response = self.client.patch(self.url, data=self.data)
        self.assertIn(
            response.status_code, (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN)
        )

    def test_patch_special_endpoints(self):
        """
        Tests that it's not possible to patch to the special endpoints
        """
        for endpoint in self.special_endpoints:
            url = self.url_detail + endpoint + '/'

            # Anonymous user
            response = self.client.patch(url, self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Logged in owner user
            self.authenticate()
            response = self.client.patch(url, self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

            # Different logged-in user
            self.authenticate(self.user_fail)
            response = self.client.patch(url, self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ApiPutTestCase:
    """
    Base test case for testing PUT access to the API
    """

    def test_put_detail(self):
        """
        PUTing to a detail view is allowed
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.put(self.url_detail, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Authorized user (owner)
            self.authenticate()
            data_before = self.client.get(self.url_detail).data
            response = self.client.put(self.url_detail, data=self.data)
            self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))
            self.assert_data_stored(data_before)

            # Different logged-in user, the object stays unchanged
            count_before = self.resource.objects.all().count()
            snapshot = self.get_detail_snapshot()
            self.authenticate(self.user_fail)
            response = self.client.put(self.url_detail, data=self.data)
            count_after = self.resource.objects.all().count()
            self.assertEqual(self.get_detail_snapshot(), snapshot)

            # Even if we PUT to a detail resource that does not belong to us,
            # the created object will have the correct user assigned.
            #
            # Currently, resources that have a 'user' field 'succeed'
            if response.status_code == status.HTTP_201_CREATED:
                obj = self.resource.objects.get(pk=response.data['id'])
                obj2 = self.resource.objects.get(pk=self.pk)
                self.assertNotEqual(
                    obj.get_owner_object().user.username,
                    obj2.get_owner_object().user.username,
                )
                self.assertEqual(obj.get_owner_object().user.username, self.user_fail)
                self.assertEqual(count_before + 1, count_after)

            else:
                # 404 for resources whose queryset is filtered by owner, they
                # don't leak that the object exists
                self.assertIn(
                    response.status_code,
                    (
                        status.HTTP_400_BAD_REQUEST,
                        status.HTTP_403_FORBIDDEN,
                        status.HTTP_404_NOT_FOUND,
                    ),
                )
                self.assertEqual(count_before, count_after)
        else:
            # Anonymous user
            response = self.client.put(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Authorized user (owner)
            self.authenticate()
            response = self.client.put(self.url_detail, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.put(self.url_detail, data=self.data)
            if self.protected_resource:
                self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))
            else:
                self.assertIn(
                    response.status_code,
                    (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
                )

    def test_put(self):
        """
        Tests PUTTING (adding) a new object
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.put(self.url, data=self.data)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        else:
            # Anonymous user
            response = self.client.put(self.url, data=self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

        # Authorized user (owner)
        self.authenticate()
        response = self.client.put(self.url, data=self.data)
        self.assertIn(
            response.status_code, (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN)
        )

        # Different logged in user
        self.authenticate(self.user_fail)
        response = self.client.put(self.url, data=self.data)
        self.assertIn(
            response.status_code, (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN)
        )

    def test_put_special_endpoints(self):
        """
        Tests that it's not possible to PUT to the special endpoints
        """
        for endpoint in self.special_endpoints:
            url = self.url_detail + endpoint + '/'

            # Anonymous user
            response = self.client.put(url, self.data)
            self.assertIn(
                response.status_code,
                (status.HTTP_403_FORBIDDEN, status.HTTP_405_METHOD_NOT_ALLOWED),
            )

            # Logged in owner user
            self.authenticate()
            response = self.client.put(url, self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

            # Different logged-in user
            self.authenticate(self.user_fail)
            response = self.client.put(url, self.data)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ApiDeleteTestCase:
    """
    Base test case for testing DELETE access to the API
    """

    def test_delete_detail(self):
        """
        Tests DELETEing an object
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            count_before = self.resource.objects.all().count()
            response = self.client.delete(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
            count_after = self.resource.objects.all().count()
            self.assertEqual(count_before, count_after)

            # Different logged in user, while the object still exists
            self.authenticate(self.user_fail)
            count_before = self.resource.objects.all().count()
            response = self.client.delete(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
            count_after = self.resource.objects.all().count()
            self.assertEqual(count_before, count_after)

            # Authorized user (owner)
            self.authenticate()
            count_before = self.resource.objects.all().count()
            response = self.client.delete(self.url_detail)
            self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
            count_after = self.resource.objects.all().count()
            self.assertEqual(count_before - 1, count_after)

        else:
            # Anonymous user
            response = self.client.delete(self.url_detail)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Logged in user
            self.authenticate()
            response = self.client.delete(self.url_detail)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.delete(self.url_detail)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

    def test_delete(self):
        """
        DELETEing to the overview is not allowed
        """
        if self.resource is None:
            return

        if self.private_resource:
            # Anonymous user
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

            # Authorized user (owner)
            self.authenticate()
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.delete(self.url)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        else:
            # Anonymous user
            response = self.client.delete(self.url)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Authorized user (owner)
            self.authenticate()
            response = self.client.delete(self.url)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

            # Different logged in user
            self.authenticate(self.user_fail)
            response = self.client.delete(self.url)
            self.assertIn(
                response.status_code,
                (status.HTTP_405_METHOD_NOT_ALLOWED, status.HTTP_403_FORBIDDEN),
            )

    def test_delete_special_endpoints(self):
        """
        Tests that it's not possible to delete to the special endpoints
        """
        for endpoint in self.special_endpoints:
            url = self.url_detail + endpoint + '/'

            # Anonymous
            response = self.client.delete(url)
            self.assertIn(
                response.status_code,
                (status.HTTP_403_FORBIDDEN, status.HTTP_405_METHOD_NOT_ALLOWED),
            )

            # Logged in owner user
            self.authenticate()
            response = self.client.delete(url)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

            # Different logged-in user
            self.authenticate(self.user_fail)
            response = self.client.delete(url)
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ApiBaseResourceTestCase(
    BaseTestCase,
    ApiBaseTestCase,
    ApiGetTestCase,
    ApiPostTestCase,
    ApiDeleteTestCase,
    ApiPutTestCase,
    ApiPatchTestCase,
):
    """
    Base test case for the REST API

    All logic happens in the Api*TestCase classes
    """

    pass


class ExerciseCrudApiTestCase(BaseTestCase, ApiBaseTestCase):
    """
    Testcase for the exercise API endpoints
    """

    def skip_test(self):
        if self.__class__.__name__ == 'ExerciseCrudApiTestCase':
            self.skipTest('not testing base test class')

    def test_get_overview_anonymous_user(self):
        self.skip_test()

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_get_detail_anonymous_user(self):
        self.skip_test()

        response = self.client.get(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_get_overview_user(self):
        self.skip_test()

        self.authenticate('test')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_get_detail_user(self):
        self.skip_test()

        self.authenticate('test')
        response = self.client.get(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_patch_anonymous(self):
        self.skip_test()

        for key in self.data:
            response = self.client.patch(self.url_detail, data={key: self.data[key]})
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_patch_user_unverified_email(self):
        self.skip_test()

        self.authenticate('test')
        for key in self.data:
            response = self.client.patch(self.url_detail, data={key: self.data[key]})
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_patch_user_verified_email(self):
        self.skip_test()

        self.authenticate('trainer1')
        for key in self.data:
            response = self.client.patch(self.url_detail, data={key: self.data[key]})
            self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_post_user_anonymous(self):
        self.skip_test()

        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_post_user_unverified_email(self):
        self.skip_test()

        self.authenticate('test')
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_post_user_verified_email(self):
        self.skip_test()

        self.authenticate('trainer1')
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_put_user_anonymous(self):
        self.skip_test()

        response = self.client.put(self.url_detail, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_put_user_unverified_email(self):
        self.skip_test()

        self.authenticate('test')
        response = self.client.put(self.url_detail, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_put_user_verified_email(self):
        self.skip_test()

        self.authenticate('trainer1')
        response = self.client.put(self.url_detail, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_delete_anonymous(self):
        self.skip_test()

        response = self.client.delete(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_user_unverified_email(self):
        self.skip_test()

        self.authenticate('test')
        response = self.client.delete(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_user_verified_email(self):
        self.skip_test()

        self.authenticate('trainer1')
        response = self.client.delete(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_user_with_permissions(self):
        self.skip_test()

        self.authenticate('admin')
        response = self.client.delete(self.url_detail)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
