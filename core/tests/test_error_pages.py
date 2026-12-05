from types import SimpleNamespace
from unittest.mock import patch

from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, override_settings

from zupa import error_views


class ErrorPageTests(SimpleTestCase):
    def request(self, *, authenticated=False, urlconf='zupa.urls'):
        request = RequestFactory().get('/broken-page/')
        request.user = SimpleNamespace(is_authenticated=authenticated)
        request.urlconf = urlconf
        return request

    @patch('zupa.error_views._is_public_schema', return_value=False)
    def test_every_supported_status_uses_the_same_sanitized_template(self, _public):
        expected_statuses = {
            400, 401, 403, 404, 405, 408, 409,
            429, 500, 501, 502, 503, 504,
        }

        self.assertEqual(set(error_views.ERROR_PAGES), expected_statuses)
        for status_code, page in error_views.ERROR_PAGES.items():
            with self.subTest(status_code=status_code):
                response = error_views.error_response(self.request(), status_code)
                content = response.content.decode()
                self.assertEqual(response.status_code, status_code)
                self.assertIn(str(status_code), content)
                self.assertIn(page['title'], content)
                self.assertEqual(response['Cache-Control'], 'private, no-store')

    @patch('zupa.error_views._is_public_schema', return_value=False)
    def test_standard_django_handlers_use_shared_error_page(self, _public):
        request = self.request()

        self.assertEqual(error_views.bad_request(request).status_code, 400)
        self.assertEqual(error_views.permission_denied(request).status_code, 403)
        self.assertEqual(error_views.csrf_failure(request).status_code, 403)
        self.assertEqual(error_views.page_not_found(request).status_code, 404)
        self.assertEqual(error_views.server_error(request).status_code, 500)

    @override_settings(ROOT_URLCONF='zupa.urls_public')
    @patch('zupa.error_views._is_public_schema', return_value=True)
    def test_public_error_returns_to_control_plane_without_tenant_lookup(self, _public):
        response = error_views.error_response(
            self.request(urlconf='zupa.urls_public'),
            503,
        )
        content = response.content.decode()

        self.assertIn('e-Župa', content)
        self.assertIn('href="/admin/"', content)

    @patch('zupa.error_views._is_public_schema', return_value=False)
    def test_authenticated_tenant_error_returns_to_application(self, _public):
        response = error_views.error_response(
            self.request(authenticated=True),
            403,
        )

        self.assertIn('href="/app/"', response.content.decode())

    @patch('zupa.error_views._is_public_schema', return_value=False)
    def test_unknown_status_is_not_rendered_as_a_different_error(self, _public):
        with self.assertRaises(Http404):
            error_views.error_response(self.request(), 418)
