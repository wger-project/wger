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
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

# Django
from django.template import (
    Context,
    Template,
)
from django.urls import reverse

# wger
from wger.core.models import Language
from wger.core.tests.base_testcase import WgerTestCase


class BreadcrumbTagTestCase(WgerTestCase):
    """
    Tests the breadcrumb template tags
    """

    def render(self, template_string: str, context: dict | None = None) -> str:
        return Template('{% load wger_extras %}' + template_string).render(Context(context))

    def test_links_all_but_last(self):
        """
        Every breadcrumb links to its view, except the last one which is the current page
        """
        language = Language.objects.get(short_name='de')
        html = self.render(
            '{% breadcrumb "Languages" "core:language:overview" %}'
            '{% breadcrumb_raw "Deutsch" "core:language:view" pk %}'
            '{% breadcrumb_raw "Edit" "/some/url/" %}'
            '{% render_breadcrumbs %}',
            {'pk': language.pk},
        )

        overview_url = reverse('core:language:overview')
        view_url = reverse('core:language:view', args=[language.pk])
        self.assertInHTML(
            f'<li class="breadcrumb-item"><a href="{overview_url}">Languages</a></li>', html
        )
        self.assertInHTML(
            f'<li class="breadcrumb-item"><a href="{view_url}">Deutsch</a></li>', html
        )
        self.assertInHTML(
            '<li class="breadcrumb-item active" aria-current="page">Edit</li>',
            html,
        )
        self.assertNotIn('/some/url/', html)

    def test_url_fallback(self):
        """
        A value that can't be reversed is used as the URL itself
        """
        html = self.render(
            '{% breadcrumb_raw "Ingredient" "/en/nutrition/ingredient/1/view/" %}'
            '{% breadcrumb_raw "Last" "/" %}'
            '{% render_breadcrumbs %}'
        )
        self.assertInHTML(
            '<li class="breadcrumb-item">'
            '<a href="/en/nutrition/ingredient/1/view/">Ingredient</a></li>',
            html,
        )

    def test_label_is_escaped(self):
        """
        Labels coming from variables are escaped
        """
        html = self.render(
            '{% breadcrumb_raw name "/" %}{% render_breadcrumbs %}',
            {'name': '<b>bold</b>'},
        )
        self.assertIn('&lt;b&gt;bold&lt;/b&gt;', html)
        self.assertNotIn('<b>', html)

    def test_no_breadcrumbs(self):
        """
        Nothing is rendered without breadcrumbs
        """
        self.assertEqual(self.render('{% render_breadcrumbs %}').strip(), '')


class BreadcrumbPageTestCase(WgerTestCase):
    """
    Tests the breadcrumbs on a page that extends the base template
    """

    def test_language_detail(self):
        """
        Breadcrumbs added in a child template are rendered by the base template
        """
        self.user_login('admin')
        language = Language.objects.get(short_name='de')
        response = self.client.get(reverse('core:language:view', kwargs={'pk': language.pk}))

        overview_url = reverse('core:language:overview')
        self.assertContains(
            response,
            f'<li class="breadcrumb-item"><a href="{overview_url}">Languages</a></li>',
        )
        self.assertContains(
            response,
            f'<li class="breadcrumb-item active" aria-current="page">{language}</li>',
        )
