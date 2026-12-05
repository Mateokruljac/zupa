from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from pastoral.context_processors import PUBLIC_ADMIN_THEME, pastoral_globals


class PublicControlPlaneContextTests(SimpleTestCase):
    @patch('pastoral.context_processors.ParishDataService.for_request')
    @patch('pastoral.context_processors.current_platform_color')
    @patch('pastoral.context_processors._is_public_schema', return_value=True)
    def test_public_admin_never_reads_tenant_settings_or_parish(
        self,
        _is_public,
        current_platform_color,
        parish_data_service,
    ):
        request = RequestFactory().get('/admin/')
        request.user = SimpleNamespace(is_authenticated=True)
        request.resolver_match = SimpleNamespace(namespace='control_plane_admin')

        context = pastoral_globals(request)

        current_platform_color.assert_not_called()
        parish_data_service.assert_not_called()
        self.assertEqual(context['technical_admin_theme'], PUBLIC_ADMIN_THEME)
        self.assertEqual(context['nav_items'], [])
        self.assertEqual(context['nav_sections'], [])
        self.assertEqual(context['platform_color'], context['parish_settings'])
