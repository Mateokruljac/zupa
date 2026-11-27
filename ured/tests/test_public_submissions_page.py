"""Regresijski testovi filtera stranice javnih prijava."""
from datetime import date
from types import SimpleNamespace
from unittest import TestCase

from ured.services.public_submissions_page import (
    _section_title_for_field,
    public_submissions_context,
)


class PublicSubmissionsContextTests(TestCase):
    """Neispravan query string ne smije srušiti administracijsku stranicu."""

    def test_named_fields_use_the_declarative_section_specification(self):
        self.assertEqual(
            _section_title_for_field(
                'prijava-vjencanje',
                {'name': 'zarucnica_ime', 'label': 'Ime zaručnice'},
            ),
            'Zaručnica',
        )

    def test_legacy_label_fallback_preserves_existing_sections(self):
        expectations = (
            ('prijava-krizma', 'Škola kandidata', 'Škola i priprava'),
            ('prijava-pricest', 'Datum krštenja', 'Krštenje'),
            ('prijava-krsenje', 'Napomena', 'Kumovi'),
            ('prijava-vjencanje', 'Ime svjedoka', 'Kumovi'),
        )
        for form_type, label, expected_section in expectations:
            with self.subTest(form_type=form_type, label=label):
                self.assertEqual(
                    _section_title_for_field(
                        form_type,
                        {'name': '', 'label': label},
                    ),
                    expected_section,
                )

    def test_unknown_legacy_form_has_no_section(self):
        self.assertIsNone(_section_title_for_field(
            'unknown',
            {'name': '', 'label': 'Polje'},
        ))

    def test_invalid_import_year_falls_back_to_current_year(self):
        request = SimpleNamespace(GET={'year': 'nije-godina'})

        context = public_submissions_context(
            {'publicSubmissions': []},
            request,
        )

        self.assertEqual(context['import_year'], date.today().year)
