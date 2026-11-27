"""Ulica ima naziv i grad, bez zone ili kvarta."""
import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory

from zupa_vjernici.forms import StreetForm
from zupa_vjernici.models import Person, Street
from zupa_vjernici.page_actions import (
    handle_family_action,
    handle_streets_and_visits_action,
)
from zupa_vjernici.services.api_action_handlers.families import (
    delete_contribution,
    delete_family_member,
    upsert_contribution,
)
from zupa_vjernici.services.api_action_handlers.streets import upsert_street
from zupa_vjernici.services.family_card import family_card_snapshot
from zupa_vjernici.services.household_records import (
    _contribution_defaults,
    _spouse_sacrament_labels,
)
from zupa_vjernici.services.membership_timeline import build_membership_timeline
from zupa_vjernici.services.person_identity import sex_from_relation
from zupa_vjernici.services.street_records import (
    street_as_legacy_record,
    street_field_defaults_from_legacy,
)
from zupa_vjernici.services.streets import (
    _sorted_streets,
    _street_map_context,
    streets_page_context,
)


class PersonIdentityTests(unittest.TestCase):
    def test_relation_sex_mapping_preserves_the_existing_default(self):
        self.assertEqual(sex_from_relation('majka'), Person.Sex.FEMALE)
        self.assertEqual(sex_from_relation('otac'), Person.Sex.MALE)
        self.assertEqual(sex_from_relation('nepoznato'), Person.Sex.MALE)


class FamilyPageActionDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/obitelji/', {})
        self.parish_data_service = SimpleNamespace()

    def test_other_page_and_unknown_action_are_not_claimed(self):
        dispatch = handle_family_action.__wrapped__

        self.assertFalse(dispatch(
            self.request,
            'ulice',
            'save_family_member',
            {},
            self.parish_data_service,
        ))
        self.assertFalse(dispatch(
            self.request,
            'obitelji',
            'unknown',
            {},
            self.parish_data_service,
        ))

    @patch('zupa_vjernici.page_actions._save_family_member_action')
    def test_known_action_is_dispatched_with_existing_arguments(self, handler):
        dispatch = handle_family_action.__wrapped__
        parish_data = {'families': []}

        handled = dispatch(
            self.request,
            'obitelji',
            'save_family_member',
            parish_data,
            self.parish_data_service,
        )

        self.assertTrue(handled)
        handler.assert_called_once_with(
            self.request,
            parish_data,
            self.parish_data_service,
        )


class StreetsAndVisitsActionDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/ulice/', {})
        self.parish_data_service = SimpleNamespace()

    def test_unknown_page_action_pair_is_not_claimed(self):
        handled = handle_streets_and_visits_action.__wrapped__(
            self.request,
            'obitelji',
            'upsert_street',
            {},
            self.parish_data_service,
        )

        self.assertFalse(handled)

    @patch('zupa_vjernici.page_actions._upsert_street_action')
    def test_street_action_is_dispatched_with_existing_arguments(self, handler):
        parish_data = {'streets': []}

        handled = handle_streets_and_visits_action.__wrapped__(
            self.request,
            'ulice',
            'upsert_street',
            parish_data,
            self.parish_data_service,
        )

        self.assertTrue(handled)
        handler.assert_called_once_with(
            self.request,
            parish_data,
            self.parish_data_service,
        )


class StreetCityTests(unittest.TestCase):
    def test_form_asks_for_street_and_city(self):
        form = StreetForm()
        self.assertEqual(form.fields['name'].label, 'Ulica')
        self.assertEqual(form.fields['city'].label, 'Grad')
        self.assertNotIn('zone', form.fields)

    def test_model_stores_city_instead_of_zone(self):
        field_names = {field.name for field in Street._meta.fields}
        self.assertIn('city', field_names)
        self.assertNotIn('zone', field_names)

    def test_legacy_record_uses_city(self):
        street = Street(
            public_identifier='st1',
            name='Ilica',
            city='Zagreb',
            sort_order=1,
        )
        record = street_as_legacy_record(street)
        self.assertEqual(record['city'], 'Zagreb')
        self.assertNotIn('zone', record)
        self.assertEqual(
            street_field_defaults_from_legacy(record)['city'],
            'Zagreb',
        )

    def test_upsert_stores_city(self):
        parish_data = {'streets': []}
        result = upsert_street(parish_data, {'name': 'Ilica', 'city': 'Zagreb'})
        self.assertTrue(result['ok'])
        self.assertEqual(result['item']['city'], 'Zagreb')
        self.assertNotIn('zone', result['item'])


class StreetsPageContextTests(unittest.TestCase):
    def test_family_count_sort_uses_name_as_stable_tiebreaker(self):
        streets = [
            {'id': 's2', 'name': 'Zelena'},
            {'id': 's1', 'name': 'Aleja'},
            {'id': 's3', 'name': 'Brdska'},
        ]

        sorted_streets = _sorted_streets(
            streets,
            {'s1': 2, 's2': 2, 's3': 1},
            sort_key='families',
            sort_dir='desc',
        )

        self.assertEqual(
            [street['id'] for street in sorted_streets],
            ['s1', 's2', 's3'],
        )
        self.assertEqual(streets[0]['id'], 's2')

    def test_map_context_falls_back_to_parish_city(self):
        context = _street_map_context(
            {'id': 's1', 'name': 'Ilica', 'city': ''},
            {'city': 'Zagreb'},
            None,
        )

        self.assertEqual(context['street_map_query'], 'Ilica, Zagreb, Hrvatska')
        self.assertIn('Ilica%2C+Zagreb%2C+Hrvatska', context['street_map_embed_url'])
        self.assertEqual(context['street_history'], [])

    def test_context_preserves_filter_and_page_in_list_query(self):
        request = RequestFactory().get(
            '/pages/ulice/',
            {'q': 'Ili', 'sort': 'name', 'dir': 'asc', 'page': '2'},
        )
        streets = [
            {'id': f's{index}', 'name': f'Ilica {index}'}
            for index in range(20)
        ]

        context = streets_page_context({'streets': streets}, request)

        self.assertEqual(context['street_pagination']['page'], 2)
        self.assertEqual(
            context['street_list_query'],
            'q=Ili&sort=name&dir=asc&page=2',
        )


class FamilyCardSnapshotTests(unittest.TestCase):
    def test_snapshot_describes_only_the_open_card(self):
        card = family_card_snapshot(
            {'streets': [{'id': 'st1', 'name': 'Ilica'}]},
            {
                'id': 'fam4',
                'surname': 'Babić',
                'streetId': 'st1',
                'address': '12',
                'phone': '',
                'email': 'ana@example.com',
                'status': 'aktivna',
                'pastoralNotes': 'Posjetiti',
                'members': [{
                    'id': 'm1',
                    'givenName': 'Ana',
                    'surname': 'Babić',
                    'name': 'Ana Babić',
                    'relation': 'supruga/majka',
                    'birthDate': '1980-05-02',
                    'birthYear': 1980,
                }],
                'contributions': [{
                    'year': 2025,
                    'category': 'lukno',
                    'luknoPaid': True,
                    'luknoAmount': 20,
                }],
            },
            2026,
        )
        self.assertEqual(card['streetName'], 'Ilica')
        self.assertEqual(card['dataGaps'], ['telefon'])
        self.assertEqual(card['luknoStatus'], 'none')
        self.assertEqual(card['members'][0]['birthYear'], '1980')
        self.assertEqual(card['pastoralNotes'], 'Posjetiti')

    def test_current_year_without_payment_is_unpaid(self):
        card = family_card_snapshot(
            {'streets': []},
            {
                'id': 'fam4',
                'phone': '091',
                'email': 'ana@example.com',
                'streetId': 'st1',
                'members': [],
                'contributions': [{
                    'year': 2026,
                    'category': 'lukno',
                    'luknoPaid': False,
                    'luknoAmount': 10,
                }],
            },
            2026,
        )
        self.assertEqual(card['luknoStatus'], 'unpaid')
        self.assertEqual(card['dataGaps'], [])

    def test_gift_category_does_not_count_as_lukno_status(self):
        card = family_card_snapshot(
            {'streets': []},
            {
                'id': 'fam5',
                'phone': '091',
                'email': 'ana@example.com',
                'streetId': 'st1',
                'members': [],
                'contributions': [{
                    'year': 2026,
                    'category': 'obiteljski_dar',
                    'luknoPaid': False,
                    'luknoAmount': 300,
                    'luknoPaidAt': '2026-01-05',
                }],
            },
            2026,
        )
        self.assertEqual(card['luknoStatus'], 'none')
        self.assertEqual(card['contributions'][0]['categoryLabel'], 'Obiteljski dar')


class FamilyContributionMutationTests(unittest.TestCase):
    def setUp(self):
        self.parish_data = {
            'families': [{
                'id': 'fam1',
                'members': [{'id': 'member1'}],
                'contributions': [{'id': 'payment1', 'year': 2026}],
            }],
        }

    def test_zero_amount_is_not_replaced_with_default_amount(self):
        result = upsert_contribution(
            self.parish_data,
            {
                'family_id': 'fam1',
                'year': 2026,
                'category': 'lukno',
                'amount': 0,
                'paid_at': '2026-10-29',
            },
        )

        self.assertTrue(result['ok'])
        self.assertEqual(result['item']['luknoAmount'], 0)

    def test_missing_member_delete_is_reported_as_not_found(self):
        result = delete_family_member(
            self.parish_data,
            {'family_id': 'fam1', 'member_id': 'missing'},
        )

        self.assertEqual(result, {'ok': False, 'error': 'not_found'})

    def test_missing_contribution_delete_is_reported_as_not_found(self):
        result = delete_contribution(
            self.parish_data,
            {'family_id': 'fam1', 'contribution_id': 'missing'},
        )

        self.assertEqual(result, {'ok': False, 'error': 'not_found'})


class HouseholdRecordProjectionTests(unittest.TestCase):
    def test_contribution_defaults_preserve_fallbacks_and_zero_amount(self):
        defaults = _contribution_defaults({
            'year': 'invalid',
            'category': 'unknown',
            'luknoPaid': True,
            'luknoAmount': 0,
            'churchDonation': '12.50',
        })

        self.assertEqual(defaults['year'], 0)
        self.assertEqual(
            defaults['category'],
            'lukno',
        )
        self.assertEqual(defaults['lukno_amount'], 0)
        self.assertEqual(float(defaults['church_donation']), 12.5)
        self.assertTrue(defaults['lukno_paid'])

    def test_spouse_sacrament_labels_are_derived_from_legacy_fields(self):
        self.assertIsNone(_spouse_sacrament_labels({}))
        self.assertEqual(
            _spouse_sacrament_labels({
                'baptismDate': '1980-01-01',
                'weddingCivil': 'Zagreb',
            }),
            ['krštenje', 'vjenčanje'],
        )

class MembershipTimelineTests(unittest.TestCase):
    def test_builds_join_relation_change_and_leave(self):
        versions = [
            SimpleNamespace(
                public_identifier='m1',
                historical_name='Ana Babić',
                role='dijete',
                date_from=date(2020, 1, 1),
                date_to=date(2023, 5, 31),
                created_at=datetime(2020, 1, 1),
            ),
            SimpleNamespace(
                public_identifier='m1',
                historical_name='Ana Babić',
                role='odselio',
                date_from=date(2023, 6, 1),
                date_to=date(2024, 12, 31),
                created_at=datetime(2023, 6, 1),
            ),
        ]
        events = build_membership_timeline(versions)
        types = [event['type'] for event in events]
        self.assertEqual(types, ['left', 'relation_changed', 'joined'])
        relation_event = events[1]
        self.assertEqual(relation_event['detail'], 'dijete → odselio')
        self.assertEqual(events[0]['at'], '2025-01-01')
