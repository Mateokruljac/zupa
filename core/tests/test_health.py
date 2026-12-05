"""Liveness mora raditi bez baze, cachea i tenant razrješenja."""

import json
from unittest.mock import Mock

from django.test import RequestFactory, SimpleTestCase

from zupa import health
from zupa.middleware.health_checks import HealthCheckMiddleware


class LivenessEndpointTests(SimpleTestCase):
    def test_liveness_returns_only_sanitized_process_status(self):
        response = health.live(RequestFactory().get('/health/live/'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {'status': 'ok'})
        self.assertIn('no-store', response['Cache-Control'])

    def test_middleware_answers_before_tenant_resolution(self):
        downstream = Mock()
        middleware = HealthCheckMiddleware(downstream)

        response = middleware(RequestFactory().get('/health/live/'))

        self.assertEqual(response.status_code, 200)
        downstream.assert_not_called()

    def test_other_paths_continue_through_normal_middleware_chain(self):
        downstream = Mock(return_value='normal-response')
        middleware = HealthCheckMiddleware(downstream)
        request = RequestFactory().get('/health/ready/')

        self.assertEqual(middleware(request), 'normal-response')
        downstream.assert_called_once_with(request)
