from datetime import date, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase
from django_tenants.test.cases import TenantTestCase
from isprave.forms import (
    BaptismRegistryForm,
    FuneralRegistryForm,
    MarriageRegistryForm,
    RegistryBookForm,
)
from isprave.models import RegisterBook, RegisterEntry
from isprave.services.register_book_records import reconcile_register_books
from isprave.services.registry_books import REGISTRY_TYPE_PRESENTATION
from pastoral.models import Parish
from core.workflows import perform_transition
from sakramenti.models import (
    BaptismDetails,
    EventParticipant,
    FuneralDetails,
    MarriageDetails,
    SacramentalEvent,
)
from sakramenti.services.baptism_records import (
    _baptism_detail_values,
    reconcile_baptism_records,
    synchronize_baptism_record,
)
from sakramenti.services.family_card_sacraments import (
    family_card_public_identifier,
    sync_family_card_sacraments,
)
from sakramenti.page_actions import (
    _anointing_payload,
    _baptism_payload,
    _funeral_payload,
    _wedding_payload,
    handle_formation_action,
    handle_sacrament_action,
)
from sakramenti.services.funeral_records import _funeral_detail_values
from sakramenti.services.marriage_records import _marriage_detail_values
from zupa_vjernici.models import Person


def valid_baptism_form_data(**overrides):
    data = {
        'entry_number': '1',
        'birth_date': '2020-01-10',
        'baptism_date': '2020-02-10',
        'child_first_name': 'Ana',
        'child_last_name': 'Horvat',
        'child_sex': 'daughter',
        'baptism_place': 'Zagreb',
        'identifier_type': '',
        'identifier_value': '',
        'father_first_name': 'Ivan',
        'father_last_name': 'Horvat',
        'father_religion': 'Katolička',
        'mother_first_name': 'Marija',
        'mother_last_name': 'Horvat',
        'mother_religion': 'Katolička',
        'parents_canonically_married': 'True',
        'residence_address': 'Ilica 1, Zagreb',
        'godparent_first_name': 'Petra',
        'godparent_last_name': 'Marić',
        'minister_first_name': 'Marko',
        'minister_last_name': 'Kovač',
        'minister_role': 'župnik',
        'status': 'upis',
        'stipend': '0',
    }
    data.update(overrides)
    return data


class SacramentActionPayloadTests(SimpleTestCase):
    def test_funeral_detail_projection_preserves_legacy_values(self):
        values = _funeral_detail_values(
            {
                'deathDate': '2020-02-10',
                'birthDate': '1940-01-10',
                'massDate': '2020-03-01',
                'massTime': '18:30',
                'stipend': '30.25',
                'receivedAnointing': True,
            },
            first_name='Ivan',
            last_name='Horvat',
            deceased_name='Ivan Horvat',
            burial_date=date(2020, 2, 12),
            burial_place='Mirogoj',
            minister_first_name='Marko',
            minister_last_name='Kovač',
        )

        self.assertEqual(values['first_name'], 'Ivan')
        self.assertEqual(values['last_name'], 'Horvat')
        self.assertEqual(values['death_date'], date(2020, 2, 10))
        self.assertEqual(values['burial_date'], date(2020, 2, 12))
        self.assertEqual(values['mass_time'], time(18, 30))
        self.assertEqual(values['stipend'], Decimal('30.25'))
        self.assertTrue(values['received_anointing'])

    def test_marriage_detail_projection_preserves_legacy_name_fallbacks(self):
        values = _marriage_detail_values(
            {
                'couple': 'Ivan Horvat & Ana Marić',
                'groomSponsor': 'Marko Kovač',
                'brideSponsor': 'Petra Novak',
                'celebrant': 'Josip Radić',
                'weddingDate': '2020-06-20',
                'stipend': '40.50',
            },
            couple_name='Ivan Horvat & Ana Marić',
            witnesses_name='Marko Kovač, Petra Novak',
            groom_witness_name='Marko Kovač',
            bride_witness_name='Petra Novak',
        )

        self.assertEqual(values['groom_first_name'], 'Ivan')
        self.assertEqual(values['groom_last_name'], 'Horvat')
        self.assertEqual(values['bride_first_name'], 'Ana')
        self.assertEqual(values['bride_last_name'], 'Marić')
        self.assertEqual(values['groom_witness_last_name'], 'Kovač')
        self.assertEqual(values['bride_witness_last_name'], 'Novak')
        self.assertEqual(values['officiant_last_name'], 'Radić')
        self.assertEqual(values['marriage_date'], date(2020, 6, 20))
        self.assertEqual(values['stipend'], Decimal('40.50'))

    def test_baptism_detail_projection_preserves_legacy_name_fallbacks(self):
        values = _baptism_detail_values({
            'childName': 'Ana Horvat',
            'parents': 'Ivan Horvat / Marija Marić',
            'godparents': 'Petra Kovač',
            'celebrant': 'Marko Novak',
            'birthDate': '2020-01-01',
            'baptismDate': '2020-02-01',
            'stipend': '25.50',
        })

        self.assertEqual(values['child_first_name'], 'Ana')
        self.assertEqual(values['child_last_name'], 'Horvat')
        self.assertEqual(values['father_first_name'], 'Ivan')
        self.assertEqual(values['mother_last_name'], 'Marić')
        self.assertEqual(values['godparent_last_name'], 'Kovač')
        self.assertEqual(values['minister_last_name'], 'Novak')
        self.assertEqual(values['birth_date'], date(2020, 1, 1))
        self.assertEqual(values['stipend'], Decimal('25.50'))

    def test_baptism_payload_preserves_legacy_field_names_and_defaults(self):
        payload = _baptism_payload({
            'child_name': 'Ana Horvat',
            'birth_date': date(2020, 1, 10),
            'baptism_date': date(2020, 2, 10),
            'parents': 'Ivan i Marija Horvat',
            'godparents': '',
            'godparent_certificate_received': True,
            'celebrant': '',
            'registry_number': '1/2020',
            'status': '',
            'stipend': Decimal('25.50'),
        })

        self.assertEqual(payload, {
            'childName': 'Ana Horvat',
            'birthDate': '2020-01-10',
            'baptismDate': '2020-02-10',
            'parents': 'Ivan i Marija Horvat',
            'godparents': '',
            'godparentCertReceived': True,
            'celebrant': '',
            'registryNo': '1/2020',
            'status': 'planirano',
            'stipend': 25.5,
        })

    def test_wedding_payload_preserves_legacy_field_names_and_defaults(self):
        payload = _wedding_payload({
            'couple': 'Ana & Marko',
            'wedding_date': date(2026, 6, 1),
            'church': 'Župna crkva',
            'contact': '091 000 0000',
            'celebrant': 'vlč. Horvat',
            'preparatory_sessions': 3,
            'documents_ok': True,
            'witnesses': 'Svjedok A, Svjedok B',
            'status': 'potvrđeno',
            'stipend': Decimal('40'),
        })

        self.assertEqual(payload, {
            'couple': 'Ana & Marko',
            'weddingDate': '2026-06-01',
            'church': 'Župna crkva',
            'contact': '091 000 0000',
            'celebrant': 'vlč. Horvat',
            'preparatorySessions': 3,
            'documentsOk': True,
            'witnesses': 'Svjedok A, Svjedok B',
            'status': 'potvrđeno',
            'stipend': 40.0,
        })

    def test_funeral_payload_formats_dates_and_time_for_legacy_storage(self):
        payload = _funeral_payload({
            'deceased': 'Ivan Horvat',
            'funeral_date': date(2026, 7, 1),
            'cemetery': 'Gradsko groblje',
            'family_contact': 'Marija Horvat',
            'celebrant': 'vlč. Horvat',
            'mass_planned': True,
            'mass_date': date(2026, 7, 2),
            'mass_time': time(18, 5),
            'status': '',
            'stipend': Decimal('30'),
        })

        self.assertEqual(payload, {
            'deceased': 'Ivan Horvat',
            'funeralDate': '2026-07-01',
            'cemetery': 'Gradsko groblje',
            'familyContact': 'Marija Horvat',
            'celebrant': 'vlč. Horvat',
            'massPlanned': True,
            'massDate': '2026-07-02',
            'massTime': '18:05',
            'status': 'planirano',
            'stipend': 30.0,
        })

    def test_anointing_payload_preserves_legacy_field_names_and_defaults(self):
        payload = _anointing_payload({
            'person': 'Ivan Horvat',
            'scheduled': date(2026, 8, 1),
            'priest': '',
            'address': 'Glavna 1',
            'contact': '091 000 0000',
            'status': '',
        })

        self.assertEqual(payload, {
            'person': 'Ivan Horvat',
            'scheduled': '2026-08-01',
            'priest': '',
            'address': 'Glavna 1',
            'contact': '091 000 0000',
            'status': 'planirano',
        })


class SacramentPageActionDispatcherTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/krsenja/', {})
        self.parish_data_service = SimpleNamespace()

    def test_unknown_page_is_not_claimed(self):
        handled = handle_sacrament_action.__wrapped__(
            self.request,
            'unknown',
            'add_baptism',
            {},
            self.parish_data_service,
        )

        self.assertFalse(handled)

    @patch('sakramenti.page_actions._handle_baptism_action')
    def test_page_is_dispatched_to_its_domain_handler(self, page_handler):
        page_handler.return_value = True
        parish_data = {'baptisms': []}

        handled = handle_sacrament_action.__wrapped__(
            self.request,
            'krsenja',
            'add_baptism',
            parish_data,
            self.parish_data_service,
        )

        self.assertTrue(handled)
        page_handler.assert_called_once_with(
            self.request,
            'add_baptism',
            parish_data,
            self.parish_data_service,
        )

    def test_unknown_formation_page_is_not_claimed(self):
        handled = handle_formation_action.__wrapped__(
            self.request,
            'unknown',
            'add_confirmation_year',
            {},
            self.parish_data_service,
        )

        self.assertFalse(handled)

    @patch('sakramenti.page_actions._handle_confirmation_action')
    def test_confirmation_page_is_dispatched_to_its_handler(self, page_handler):
        page_handler.return_value = True
        parish_data = {'confirmations': []}

        handled = handle_formation_action.__wrapped__(
            self.request,
            'krizma',
            'add_confirmation_year',
            parish_data,
            self.parish_data_service,
        )

        self.assertTrue(handled)
        page_handler.assert_called_once_with(
            self.request,
            'add_confirmation_year',
            parish_data,
            self.parish_data_service,
        )


class BaptismRegistryFormTests(SimpleTestCase):
    def test_confirmation_register_cannot_be_created(self):
        available_types = {
            value for value, _label in RegistryBookForm.base_fields['book_type'].choices
        }

        self.assertNotIn('krizma', available_types)
        self.assertNotIn('krizma', RegisterBook.RegistryType.values)
        self.assertNotIn('krizma', REGISTRY_TYPE_PRESENTATION)

    def test_future_annotations_and_identifier_are_optional(self):
        form = BaptismRegistryForm(valid_baptism_form_data(), selected_year=2020)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data['parents_canonically_married'])

    def test_baptism_cannot_precede_birth(self):
        form = BaptismRegistryForm(
            valid_baptism_form_data(baptism_date='2019-12-31'),
            selected_year=2020,
        )

        self.assertFalse(form.is_valid())
        self.assertIn('baptism_date', form.errors)

    def test_identifier_type_and_value_are_validated_together(self):
        form = BaptismRegistryForm(
            valid_baptism_form_data(
                identifier_type='oib', identifier_value='123'
            ),
            selected_year=2020,
        )

        self.assertFalse(form.is_valid())
        self.assertIn('identifier_value', form.errors)


class BaptismContentHashTests(SimpleTestCase):
    def test_hash_is_deterministic_and_changes_with_business_content(self):
        record = BaptismDetails(
            birth_date=date(2020, 1, 10),
            baptism_date=date(2020, 2, 10),
            child_first_name='Ana',
            child_last_name='Horvat',
        )
        first_hash = record.calculate_content_hash()

        self.assertEqual(first_hash, record.calculate_content_hash())
        self.assertEqual(len(first_hash), 64)

        record.notes = 'Naknadni upis'
        self.assertNotEqual(first_hash, record.calculate_content_hash())


def valid_funeral_form_data(**overrides):
    data = {
        'entry_number': '1', 'physical_page': '12',
        'death_date': '2020-02-10', 'death_place': 'Zagreb',
        'first_name': 'Ivan', 'last_name': 'Horvat', 'sex': 'male',
        'birth_place': 'Split', 'birth_date': '1940-01-10',
        'identifier_type': '', 'identifier_value': '',
        'spouse_first_name': '', 'spouse_last_name': '',
        'father_first_name': 'Marko', 'father_last_name': 'Horvat',
        'mother_first_name': 'Ana', 'mother_last_name': 'Marić',
        'residence_address': 'Ilica 1, Zagreb',
        'burial_place': 'Mirogoj', 'burial_date': '2020-02-12',
        'minister_first_name': 'Petar', 'minister_last_name': 'Kovač',
        'cause_of_death': '', 'notes': '',
    }
    data.update(overrides)
    return data


class FuneralRegistryFormTests(SimpleTestCase):
    def test_optional_identifier_spouse_and_cause_are_accepted(self):
        form = FuneralRegistryForm(valid_funeral_form_data(), selected_year=2020)
        self.assertTrue(form.is_valid(), form.errors)

    def test_death_cannot_precede_birth(self):
        form = FuneralRegistryForm(
            valid_funeral_form_data(birth_date='2021-01-01'), selected_year=2020
        )
        self.assertFalse(form.is_valid())
        self.assertIn('death_date', form.errors)

    def test_burial_cannot_precede_death(self):
        form = FuneralRegistryForm(
            valid_funeral_form_data(burial_date='2020-02-09'), selected_year=2020
        )
        self.assertFalse(form.is_valid())
        self.assertIn('burial_date', form.errors)


class FuneralContentHashTests(SimpleTestCase):
    def test_hash_is_deterministic_and_changes_with_business_content(self):
        record = FuneralDetails(
            death_date=date(2020, 2, 10), first_name='Ivan', last_name='Horvat'
        )
        first_hash = record.calculate_content_hash()
        self.assertEqual(first_hash, record.calculate_content_hash())
        self.assertEqual(len(first_hash), 64)
        record.received_anointing = True
        self.assertNotEqual(first_hash, record.calculate_content_hash())


def valid_marriage_form_data(**overrides):
    data = {}
    for name, field in MarriageRegistryForm.base_fields.items():
        if name in {'entry_number', 'physical_page', 'groom_oib', 'bride_oib', 'notes'}:
            data[name] = ''
        elif name == 'marriage_date':
            data[name] = '2020-06-20'
        elif name.endswith('birth_date'):
            data[name] = '1990-01-10'
        elif name.endswith('baptism_date'):
            data[name] = '1990-03-10'
        else:
            data[name] = 'Podatak'
    data.update(overrides)
    return data


class MarriageRegistryFormTests(SimpleTestCase):
    def test_optional_oibs_notes_and_page_are_accepted(self):
        form = MarriageRegistryForm(valid_marriage_form_data(), selected_year=2020)
        self.assertTrue(form.is_valid(), form.errors)

    def test_oib_format_is_validated(self):
        form = MarriageRegistryForm(
            valid_marriage_form_data(groom_oib='123'), selected_year=2020
        )
        self.assertFalse(form.is_valid())
        self.assertIn('groom_oib', form.errors)

    def test_baptism_cannot_precede_birth(self):
        form = MarriageRegistryForm(
            valid_marriage_form_data(groom_baptism_date='1989-01-01'),
            selected_year=2020,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('groom_baptism_date', form.errors)


class MarriageContentHashTests(SimpleTestCase):
    def test_hash_changes_with_business_content(self):
        record = MarriageDetails(
            marriage_date=date(2020, 6, 20),
            groom_first_name='Ivan', bride_first_name='Ana',
        )
        first_hash = record.calculate_content_hash()
        self.assertEqual(first_hash, record.calculate_content_hash())
        record.notes = 'Dispenza'
        self.assertNotEqual(first_hash, record.calculate_content_hash())


class BaptismRegisterTemplateBindingTests(TenantTestCase):
    """Demo reset reconciles books before baptisms; entries must follow the book."""

    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Baptism register sync test'

    def setUp(self):
        self.parish = Parish.objects.create(
            slug='baptism-sync-zupa',
            settings={'name': 'Testna župa'},
            data={},
        )

    def test_sync_uses_existing_book_template_after_reconcile(self):
        reconcile_register_books(
            self.parish,
            [{
                'id': 'rk-baptism',
                'type': 'krštenja',
                'title': 'Knjiga krštenih',
                'status': 'u župi',
                'years': [2024],
            }],
        )
        register_book = RegisterBook.objects.get(
            parish=self.parish,
            public_identifier='rk-baptism',
        )
        self.assertIsNotNone(register_book.template_version_id)

        synchronize_baptism_record(
            self.parish,
            {
                'id': 'b1',
                'childName': 'Ana Horvat',
                'baptismDate': '2024-05-12',
                'baptismPlace': 'Zagreb',
                'registryNo': '2024/1',
                'parents': 'Ivan Horvat, Marija Horvat',
                'godparents': 'Petra Marić',
                'celebrant': 'vlč. Marko',
            },
        )

        register_entry = RegisterEntry.objects.get(event__public_identifier='b1')
        self.assertEqual(
            register_entry.template_version_id,
            register_book.template_version_id,
        )
        self.assertEqual(RegisterBook.objects.filter(parish=self.parish).count(), 1)


class FamilyCardStubReconciliationTests(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Family card stub test'

    def setUp(self):
        self.parish = Parish.objects.create(slug='family-card-stub')
        self.person = Person.objects.create(
            parish=self.parish,
            given_names='Ivo',
            surname='Horvat',
        )
        self.stub = SacramentalEvent.objects.create(
            parish=self.parish,
            event_type=SacramentalEvent.EventType.BAPTISM,
            public_identifier=family_card_public_identifier(
                self.person.pk,
                SacramentalEvent.EventType.BAPTISM,
            ),
            status=SacramentalEvent.Status.LEGACY_IMPORTED,
            source=SacramentalEvent.Source.LEGACY_IMPORT,
        )
        EventParticipant.objects.create(
            parish=self.parish,
            event=self.stub,
            person=self.person,
            role=EventParticipant.Role.RECIPIENT,
            historical_name='Ivo Horvat',
        )

    def test_baptism_reconcile_keeps_family_card_stubs(self):
        reconcile_baptism_records(self.parish, [])
        self.stub.refresh_from_db()
        self.assertEqual(
            self.stub.status,
            SacramentalEvent.Status.LEGACY_IMPORTED,
        )

    def test_sync_reopens_cancelled_stub_instead_of_inserting_another(self):
        perform_transition(
            self.stub,
            'cancel',
            metadata={'source': 'test'},
        )
        sync_family_card_sacraments(self.person, self.parish, ['krštenje'])
        events = SacramentalEvent.objects.filter(
            parish=self.parish,
            public_identifier=self.stub.public_identifier,
        )
        self.assertEqual(events.count(), 1)
        self.assertEqual(events.get().status, SacramentalEvent.Status.DRAFT)
