from unittest.mock import patch

from django.test import SimpleTestCase

from liturgija.services.liturgical_hilp import (
    MAX_HILP_RESPONSE_BYTES,
    _NoRedirectHandler,
    fetch_hilp_day,
)


class _Headers:
    def __init__(self, content_type):
        self.content_type = content_type

    def get_content_type(self):
        return self.content_type


class _Response:
    def __init__(self, body, content_type='text/html'):
        self.body = body
        self.headers = _Headers(content_type)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self, size):
        return self.body[:size]


class _Opener:
    def __init__(self, response):
        self.response = response

    def open(self, request, timeout):
        return self.response


class HilpFetchSecurityTests(SimpleTestCase):
    def test_redirect_handler_never_follows_location(self):
        handler = _NoRedirectHandler()

        result = handler.redirect_request(None, None, 302, 'Found', {}, 'http://127.0.0.1/')

        self.assertIsNone(result)

    @patch('liturgija.services.liturgical_hilp.cache.get', return_value=None)
    @patch('liturgija.services.liturgical_hilp.urllib.request.build_opener')
    def test_non_html_response_is_rejected(self, build_opener, _cache_get):
        build_opener.return_value = _Opener(_Response(b'{}', 'application/json'))

        self.assertIsNone(fetch_hilp_day('2026-12-25'))

    @patch('liturgija.services.liturgical_hilp.cache.get', return_value=None)
    @patch('liturgija.services.liturgical_hilp.urllib.request.build_opener')
    def test_oversized_response_is_rejected(self, build_opener, _cache_get):
        build_opener.return_value = _Opener(
            _Response(b'x' * (MAX_HILP_RESPONSE_BYTES + 1)),
        )

        self.assertIsNone(fetch_hilp_day('2026-12-25'))
