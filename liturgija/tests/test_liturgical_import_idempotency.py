from datetime import date

from django.db import IntegrityError, transaction
from django_tenants.test.cases import TenantTestCase

from liturgija.models import LiturgicalCalendarEntry


class LiturgicalCalendarIdentityTests(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Liturgical import identity test'

    def test_provider_date_and_name_are_unique(self):
        identity = {
            'provider': LiturgicalCalendarEntry.Provider.ROMCAL_CROATIA,
            'date': date(2027, 1, 1),
            'name': 'Sveta Marija Bogorodica',
        }
        LiturgicalCalendarEntry.objects.create(**identity)

        with self.assertRaises(IntegrityError), transaction.atomic():
            LiturgicalCalendarEntry.objects.create(**identity)

    def test_same_day_can_still_contain_different_celebrations(self):
        common = {
            'provider': LiturgicalCalendarEntry.Provider.ROMCAL_CROATIA,
            'date': date(2027, 1, 2),
        }

        LiturgicalCalendarEntry.objects.create(name='Svagdan', **common)
        LiturgicalCalendarEntry.objects.create(name='Sveti Bazilije', **common)

        self.assertEqual(
            LiturgicalCalendarEntry.objects.filter(**common).count(),
            2,
        )
