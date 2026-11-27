from django.test import RequestFactory, SimpleTestCase

from pastoral.view_modules.authentication import _otp_login_context
from pastoral.views import _resolve_admin_page


class AdminPageResolutionTests(SimpleTestCase):
    def test_active_page_passes_through(self):
        request = RequestFactory().get('/pages/blagajna/')

        page, response = _resolve_admin_page(request, 'blagajna')

        self.assertEqual(page, 'blagajna')
        self.assertIsNone(response)

    def test_removed_reminders_page_preserves_query_and_selects_view(self):
        request = RequestFactory().get('/pages/podsjetnici/?year=2026')

        page, response = _resolve_admin_page(request, 'podsjetnici')

        self.assertEqual(page, 'kalendar')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/pages/kalendar/', response.url)
        self.assertIn('year=2026', response.url)
        self.assertIn('view=reminders', response.url)

    def test_post_to_removed_page_is_forwarded_to_replacement(self):
        request = RequestFactory().post('/pages/zadaci/', {})

        page, response = _resolve_admin_page(request, 'zadaci')

        self.assertEqual(page, 'kalendar')
        self.assertIsNone(response)


class LoginContextTests(SimpleTestCase):
    def test_otp_context_has_both_forms_and_recipient(self):
        context = _otp_login_context(
            email='zupnik@example.com',
            recipient='m***@example.com',
        )

        self.assertTrue(context['otp_mode'])
        self.assertEqual(context['email'], 'zupnik@example.com')
        self.assertEqual(context['otp_recipient'], 'm***@example.com')
        self.assertIn('form', context)
        self.assertIn('otp_form', context)
