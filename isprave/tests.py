"""Regresijski testovi pomoćnih funkcija matičnih knjiga."""
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from isprave.forms import (
    BaptismRegistryForm,
    FuneralRegistryForm,
    MarriageRegistryForm,
    RegistryRecordForm,
)
from isprave.page_actions import (
    _find_registry_book,
    _parse_registry_year,
    _registry_book_payload,
    _registry_record_date,
    _registry_record_form,
    _update_last_registry_entry,
    handle_registry_books_action,
)


class RegistryPageActionHelperTests(SimpleTestCase):
    def test_registry_year_parser_rejects_missing_and_non_numeric_values(self):
        self.assertEqual(_parse_registry_year('2026'), 2026)
        self.assertIsNone(_parse_registry_year('not-a-year'))
        self.assertIsNone(_parse_registry_year(None))

    def test_registry_book_payload_keeps_legacy_keys_and_defaults(self):
        payload = _registry_book_payload({
            'title': 'Kršteni',
            'book_type': 'krštenja',
            'last_entry': date(2026, 1, 2),
        })

        self.assertEqual(payload, {
            'title': 'Kršteni',
            'type': 'krštenja',
            'location': '',
            'lastEntry': '2026-01-02',
            'lastNo': '',
            'custodian': '',
            'status': 'u župi',
            'notes': '',
        })

    def test_last_entry_only_moves_forward(self):
        registry_book = {'lastEntry': '2026-03-01', 'lastNo': '3'}

        _update_last_registry_entry(
            registry_book,
            {'registry_number': '2'},
            '2026-02-01',
        )
        self.assertEqual(registry_book, {
            'lastEntry': '2026-03-01',
            'lastNo': '3',
        })

        _update_last_registry_entry(
            registry_book,
            {'registry_number': '4'},
            '2026-04-01',
        )
        self.assertEqual(registry_book, {
            'lastEntry': '2026-04-01',
            'lastNo': '4',
        })

    def test_registry_book_lookup_uses_the_stable_public_identifier(self):
        parish_data = {
            'registryBooks': [
                {'id': 'book-1', 'title': 'Kršteni'},
                {'id': 'book-2', 'title': 'Vjenčani'},
            ],
        }

        self.assertEqual(
            _find_registry_book(parish_data, 'book-2'),
            {'id': 'book-2', 'title': 'Vjenčani'},
        )
        self.assertIsNone(_find_registry_book(parish_data, 'missing'))

    def test_registry_type_selects_the_existing_form_contract(self):
        form_expectations = {
            'krštenja': BaptismRegistryForm,
            'vjenčanja': MarriageRegistryForm,
            'umrli': FuneralRegistryForm,
            'ostalo': RegistryRecordForm,
        }

        for registry_type, expected_form_class in form_expectations.items():
            with self.subTest(registry_type=registry_type):
                form = _registry_record_form({}, registry_type, 2026)
                self.assertIsInstance(form, expected_form_class)

    def test_registry_type_selects_its_existing_business_date(self):
        dates = {
            'baptism_date': date(2026, 1, 1),
            'marriage_date': date(2026, 2, 2),
            'death_date': date(2026, 3, 3),
            'record_date': date(2026, 4, 4),
        }

        self.assertEqual(_registry_record_date(dates, 'krštenja'), dates['baptism_date'])
        self.assertEqual(_registry_record_date(dates, 'vjenčanja'), dates['marriage_date'])
        self.assertEqual(_registry_record_date(dates, 'umrli'), dates['death_date'])
        self.assertEqual(_registry_record_date(dates, 'ostalo'), dates['record_date'])


class RegistryPageActionDispatcherTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/maticne-knjige/', {})
        self.data_service = SimpleNamespace()

    def test_other_page_and_unknown_action_are_not_claimed(self):
        dispatch = handle_registry_books_action.__wrapped__

        self.assertFalse(dispatch(
            self.request,
            'potvrde',
            'add_registry_year',
            {},
            self.data_service,
        ))
        self.assertFalse(dispatch(
            self.request,
            'maticne-knjige',
            'unknown',
            {},
            self.data_service,
        ))

    @patch('isprave.page_actions._add_registry_year_action')
    def test_known_action_is_dispatched(self, handler):
        parish_data = {'registryBooks': []}

        handled = handle_registry_books_action.__wrapped__(
            self.request,
            'maticne-knjige',
            'add_registry_year',
            parish_data,
            self.data_service,
        )

        self.assertTrue(handled)
        handler.assert_called_once_with(
            self.request,
            parish_data,
            self.data_service,
        )
