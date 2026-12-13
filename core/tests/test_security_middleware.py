from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from django.conf import settings
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from zupa.middleware.security_headers import SecurityHeadersMiddleware
from zupa.middleware.session_security import (
    ISSUED_AT_KEY,
    LAST_SEEN_KEY,
    SessionSecurityMiddleware,
)


class SecurityHeadersMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = SecurityHeadersMiddleware(lambda request: HttpResponse('ok'))

    def test_sensitive_response_is_not_cacheable_and_has_server_request_id(self):
        request = self.factory.get('/app/')
        request.user = SimpleNamespace(is_authenticated=True)

        response = self.middleware(request)

        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['Cross-Origin-Resource-Policy'], 'same-origin')
        self.assertEqual(response['X-Permitted-Cross-Domain-Policies'], 'none')
        UUID(response['X-Request-ID'])
        self.assertEqual(request.correlation_id, UUID(response['X-Request-ID']))

    def test_public_static_response_is_not_forced_to_no_store(self):
        request = self.factory.get('/static/app.css')
        request.user = SimpleNamespace(is_authenticated=False)

        response = self.middleware(request)

        self.assertNotIn('Cache-Control', response)


@override_settings(
    SESSION_IDLE_TIMEOUT_SECONDS=1_800,
    SESSION_ABSOLUTE_TIMEOUT_SECONDS=28_800,
    SESSION_TOUCH_INTERVAL_SECONDS=60,
)
class SessionSecurityMiddlewareTests(SimpleTestCase):
    def _request(self, session):
        request = RequestFactory().get('/app/')
        request.user = SimpleNamespace(is_authenticated=True)
        request.session = session
        return request

    @patch('zupa.middleware.session_security.logout')
    @patch('zupa.middleware.session_security.time.time', return_value=10_000)
    def test_idle_session_is_logged_out(self, _time, mocked_logout):
        request = self._request({ISSUED_AT_KEY: 9_000, LAST_SEEN_KEY: 8_199})
        middleware = SessionSecurityMiddleware(lambda req: HttpResponse('ok'))

        middleware(request)

        mocked_logout.assert_called_once_with(request)

    @patch('zupa.middleware.session_security.logout')
    @patch('zupa.middleware.session_security.time.time', return_value=30_000)
    def test_absolute_session_lifetime_is_enforced(self, _time, mocked_logout):
        request = self._request({ISSUED_AT_KEY: 1_200, LAST_SEEN_KEY: 29_999})
        middleware = SessionSecurityMiddleware(lambda req: HttpResponse('ok'))

        middleware(request)

        mocked_logout.assert_called_once_with(request)

    @patch('zupa.middleware.session_security.time.time', return_value=10_000)
    def test_active_session_is_initialized_and_touched(self, _time):
        request = self._request({})
        middleware = SessionSecurityMiddleware(lambda req: HttpResponse('ok'))

        middleware(request)

        self.assertEqual(request.session[ISSUED_AT_KEY], 10_000)
        self.assertEqual(request.session[LAST_SEEN_KEY], 10_000)

    def test_argon2_is_primary_password_hasher(self):
        self.assertEqual(
            settings.PASSWORD_HASHERS[0],
            'django.contrib.auth.hashers.Argon2PasswordHasher',
        )
