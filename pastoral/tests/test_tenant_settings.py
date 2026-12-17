from unittest.mock import patch

from django.core.exceptions import ValidationError
from django_tenants.test.cases import TenantTestCase

from core.models import Settings
from pastoral.models import Parish
from pastoral.services.tenant_settings import TenantSettingsService


class TenantSettingsServiceTests(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Tenant settings test'

    def setUp(self):
        self.parish = Parish.objects.create(
            slug='testna-zupa',
            settings={
                'name': 'Stari naziv',
                'city': 'Zagreb',
                'diocese': 'Zagrebačka nadbiskupija',
                'pastor': 'Stari župnik',
                'legacyKey': 'sačuvaj me',
                'primaryColor': '#ffffff',
            },
        )
        self.service = TenantSettingsService(self.parish)

    def test_load_merges_identity_with_canonical_appearance_store(self):
        Settings.save_platform_color({
            'primaryColor': '#123456',
            'accentColor': '#abcdef',
        })

        loaded = self.service.load()

        self.assertEqual(loaded['name'], 'Stari naziv')
        self.assertEqual(loaded['primaryColor'], '#123456')
        self.assertEqual(loaded['accentColor'], '#abcdef')
        self.assertEqual(loaded['_parishId'], 'testna-zupa')

    @patch(
        'pastoral.services.admin_interface_theme.synchronize_admin_interface_theme'
    )
    def test_save_updates_both_stores_and_preserves_unknown_existing_keys(
        self,
        synchronize_theme,
    ):
        updated = self.service.save({
            'name': 'Nova župa',
            'email': 'ured@nova-zupa.hr',
            'primaryColor': '#A1B2C3',
            'accentColor': '#102030',
        })

        self.parish.refresh_from_db()
        self.assertEqual(self.parish.settings['name'], 'Nova župa')
        self.assertEqual(self.parish.settings['legacyKey'], 'sačuvaj me')
        self.assertNotIn('primaryColor', self.parish.settings)
        self.assertEqual(updated['primaryColor'], '#a1b2c3')
        self.assertEqual(Settings.load_platform_color()['accentColor'], '#102030')
        synchronize_theme.assert_called_once_with('#a1b2c3', '#102030')

    def test_invalid_values_are_rejected_before_any_write(self):
        appearance_before = Settings.load_platform_color()

        with self.assertRaises(ValidationError):
            self.service.save({
                'email': 'nije-email',
                'primaryColor': 'red',
            })

        self.parish.refresh_from_db()
        self.assertEqual(self.parish.settings['name'], 'Stari naziv')
        self.assertEqual(Settings.load_platform_color(), appearance_before)

    def test_lukno_default_is_stored_with_parish_settings(self):
        updated = self.service.save({'luknoDefaultAmount': 150})

        self.parish.refresh_from_db()
        self.assertEqual(self.parish.settings['luknoDefaultAmount'], 150)
        self.assertEqual(updated['luknoDefaultAmount'], 150)

        with self.assertRaises(ValidationError):
            self.service.save({'luknoDefaultAmount': -1})

    def test_appearance_endpoint_cannot_write_identity_or_future_secrets(self):
        appearance_before = Settings.load_platform_color()

        with self.assertRaises(ValidationError):
            self.service.update_appearance({
                'primaryColor': '#123456',
                'smtpPassword': 'secret',
            })

        self.assertEqual(Settings.load_platform_color(), appearance_before)
