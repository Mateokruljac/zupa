from datetime import timedelta
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from django_multitenant.admin_sites import control_plane_admin_site
from django_multitenant.models import Domain, Tenant, User


class ControlPlaneAdminSiteTests(TestCase):
    @override_settings(ROOT_URLCONF='zupa.urls_public')
    def test_public_admin_login_renders_without_tenant_tables(self):
        response = self.client.get('/admin/')

        self.assertRedirects(
            response,
            '/admin/login/?next=/admin/',
            fetch_redirect_response=False,
        )

    @override_settings(ROOT_URLCONF='zupa.urls_public')
    def test_platform_owner_can_render_control_plane_dashboard(self):
        owner = User.objects.create_superuser(
            'owner@example.com',
            'safe-password',
        )
        self.client.force_login(owner)

        response = self.client.get('/admin/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Tenanti i pretplate')
        self.assertNotContains(response, 'pastoral:app')

    def test_control_plane_context_marks_shared_admin_template(self):
        request = RequestFactory().get('/admin/')
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_active=True,
            is_staff=True,
            is_superuser=True,
            is_platform_owner=True,
            has_module_perms=lambda _app_label: True,
            has_perm=lambda _permission: True,
        )

        context = control_plane_admin_site.each_context(request)

        self.assertTrue(context['is_control_plane_admin'])

    def test_only_platform_owner_can_open_control_plane(self):
        request = RequestFactory().get('/admin/')
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_active=True,
            is_platform_owner=False,
        )
        self.assertFalse(control_plane_admin_site.has_permission(request))

        request.user.is_platform_owner = True
        self.assertTrue(control_plane_admin_site.has_permission(request))

    def test_control_plane_registers_only_public_tenant_models(self):
        self.assertIn(Tenant, control_plane_admin_site._registry)
        self.assertIn(Domain, control_plane_admin_site._registry)
        self.assertNotIn(User, control_plane_admin_site._registry)


class PlatformOwnerTests(TestCase):
    def test_createsuperuser_creates_the_single_platform_owner(self):
        owner = User.objects.create_superuser('owner@example.com', 'safe-password')

        self.assertTrue(owner.is_platform_owner)
        self.assertTrue(owner.is_staff)
        self.assertTrue(owner.is_superuser)

        with self.assertRaisesMessage(ValueError, 'Platform owner već postoji'):
            User.objects.create_superuser('other@example.com', 'safe-password')

    def test_set_platform_owner_transfers_global_access(self):
        old_owner = User.objects.create_superuser(
            'old-owner@example.com',
            'safe-password',
        )
        new_owner = User.objects.create_user(
            'new-owner@example.com',
            'safe-password',
        )

        call_command('set_platform_owner', new_owner.email, verbosity=0)

        old_owner.refresh_from_db()
        new_owner.refresh_from_db()
        self.assertFalse(old_owner.is_platform_owner)
        self.assertFalse(old_owner.is_superuser)
        self.assertTrue(new_owner.is_platform_owner)
        self.assertTrue(new_owner.is_superuser)

    def test_non_owner_cannot_be_global_superuser(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                'tenant-user@example.com',
                'safe-password',
                is_superuser=True,
            )


class TenantSubscriptionTests(TestCase):
    def test_expiry_and_remaining_days_are_derived_from_valid_until(self):
        tenant = Tenant(
            schema_name='parish_one',
            name='Župa jedan',
            subscription_valid_until=timezone.localdate() + timedelta(days=12),
        )

        self.assertFalse(tenant.subscription_is_expired)
        self.assertEqual(tenant.subscription_days_remaining, 12)

        tenant.subscription_valid_until = timezone.localdate() - timedelta(days=1)
        self.assertTrue(tenant.subscription_is_expired)
        self.assertEqual(tenant.subscription_days_remaining, -1)

    def test_subscription_end_cannot_precede_start(self):
        tenant = Tenant(
            schema_name='parish_two',
            name='Župa dva',
            subscription_started_on=timezone.localdate(),
            subscription_valid_until=timezone.localdate() - timedelta(days=1),
        )

        with self.assertRaises(ValidationError):
            tenant.full_clean()
