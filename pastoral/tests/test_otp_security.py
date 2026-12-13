from unittest.mock import patch

from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, override_settings
from django_tenants.test.cases import TenantTestCase

from django_multitenant.models import User
from pastoral.models import OtpChallenge, Parish, ParishMembership
from pastoral.services.otp import send_login_code, verify_login_code
from zupa.middleware.tenant_access import TenantAccessMiddleware


class OtpSecurityTests(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'OTP security tenant'

    def setUp(self):
        self.parish = Parish.objects.create(slug='otp-security')
        self.user = User.objects.create_user(
            email='zupnik@example.com',
            role='vikar',  # Shared legacy role must not drive tenant access.
        )
        self.membership = ParishMembership.objects.create(
            parish=self.parish,
            user=self.user,
            role=ParishMembership.Role.PASTOR,
        )

    @staticmethod
    def _request():
        request = RequestFactory().post('/api/otp/send/')
        SessionMiddleware(lambda _request: None).process_request(request)
        return request

    @patch('pastoral.services.otp.send_otp_login_email')
    def test_challenge_uses_membership_and_is_bound_to_session(self, send_email):
        request = self._request()

        sent, result = send_login_code(request, email=self.user.email)

        self.assertTrue(sent)
        self.assertTrue(result['ok'])
        challenge = OtpChallenge.objects.get()
        self.assertEqual(challenge.role, ParishMembership.Role.PASTOR)
        self.assertEqual(request.session['otp_pending']['challenge_id'], challenge.pk)
        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.kwargs['to_email'], self.user.email)

    @patch('pastoral.services.otp.send_otp_login_email')
    def test_unknown_account_gets_generic_response_without_user_creation(self, send_email):
        request = self._request()
        before = User.objects.count()

        sent, result = send_login_code(request, email='unknown@example.com')

        self.assertTrue(sent)
        self.assertIn('Ako je račun aktivan', result['message'])
        self.assertEqual(User.objects.count(), before)
        self.assertFalse(OtpChallenge.objects.exists())
        self.assertIsNone(request.session['otp_pending']['challenge_id'])
        send_email.assert_not_called()

    @override_settings(OTP_MAX_ATTEMPTS=3)
    @patch('pastoral.services.otp.send_otp_login_email')
    def test_failed_attempt_limit_locks_and_consumes_challenge(self, send_email):
        request = self._request()
        send_login_code(request, email=self.user.email)
        pending = request.session['otp_pending']

        for expected_status in ('invalid', 'invalid', 'locked'):
            verified, status = verify_login_code(
                pending['email'],
                pending['role'],
                '111111',
                challenge_id=pending['challenge_id'],
            )
            self.assertFalse(verified)
            self.assertEqual(status, expected_status)

        challenge = OtpChallenge.objects.get(pk=pending['challenge_id'])
        self.assertTrue(challenge.used)
        self.assertIsNotNone(challenge.locked_at)
        self.assertEqual(challenge.failed_attempts, 3)

    @patch('pastoral.services.otp.send_otp_login_email')
    def test_verification_fails_after_membership_revocation(self, send_email):
        request = self._request()
        send_login_code(request, email=self.user.email)
        pending = request.session['otp_pending']
        code = send_email.call_args.kwargs['otp_code']
        ParishMembership.objects.filter(pk=self.membership.pk).update(
            status=ParishMembership.Status.REVOKED,
        )

        verified, status = verify_login_code(
            self.user.email,
            ParishMembership.Role.PASTOR,
            code,
            challenge_id=pending['challenge_id'],
        )

        self.assertFalse(verified)
        self.assertEqual(status, 'access_denied')

    def test_tenant_middleware_binds_active_membership(self):
        request = self._request()
        request.method = 'GET'
        request.path = '/app/'
        request.user = self.user
        middleware = TenantAccessMiddleware(lambda _request: HttpResponse('ok'))

        response = middleware(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(request.tenant_context.pk, self.membership.pk)
        self.assertEqual(request.parish.pk, self.parish.pk)

    def test_tenant_middleware_rejects_shared_user_without_membership(self):
        outsider = User.objects.create_user(email='outsider@example.com')
        request = self._request()
        request.method = 'GET'
        request.path = '/app/'
        request.user = outsider
        middleware = TenantAccessMiddleware(lambda _request: HttpResponse('unsafe'))

        with self.assertRaises(PermissionDenied):
            middleware(request)
