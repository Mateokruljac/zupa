"""Ugovor verzioniranih polja matičnih predložaka."""
from types import SimpleNamespace
import uuid

from django import forms
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from isprave.models import (
    RegisterBook,
    RegisterBookYear,
    RegisterEntry,
    RegisterTemplateVersion,
)
from isprave.services.template_schema import (
    attach_template_fields,
    extract_custom_values,
    normalized_field_definitions,
    template_form_definition,
    validate_custom_values,
    validate_template_definition,
)


def _version(*, fields=None, validation=None, print_configuration=None):
    return SimpleNamespace(
        pk=uuid.uuid4(),
        version_number=3,
        status='published',
        field_schema=fields or [],
        validation_schema=validation or {},
        print_configuration=print_configuration or {},
    )


class TemplateDefinitionTests(SimpleTestCase):
    def test_fields_are_stably_ordered_and_legacy_type_defaults_to_string(self):
        fields = normalized_field_definitions([
            {'code': 'second', 'label': 'Drugo', 'order': 20},
            {'code': 'first', 'label': 'Prvo', 'order': 10, 'type': 'date'},
        ])
        self.assertEqual([field['code'] for field in fields], ['first', 'second'])
        self.assertEqual(fields[1]['type'], 'string')

    def test_duplicate_or_invalid_field_code_is_rejected(self):
        with self.assertRaises(ValidationError):
            normalized_field_definitions([
                {'code': 'same'},
                {'code': 'same'},
            ])
        with self.assertRaises(ValidationError):
            normalized_field_definitions([{'code': 'nije dopušteno'}])

    def test_definition_rejects_unknown_rules_and_print_fields(self):
        version = _version(
            fields=[{'code': 'known'}],
            validation={'properties': {'unknown': {'minLength': 2}}},
        )
        with self.assertRaises(ValidationError):
            validate_template_definition(version)

        version.validation_schema = {}
        version.print_configuration = {'field_order': ['unknown']}
        with self.assertRaises(ValidationError):
            validate_template_definition(version)

    def test_invalid_pattern_is_rejected_before_publication(self):
        version = _version(
            fields=[{'code': 'reference'}],
            validation={'properties': {'reference': {'pattern': '['}}},
        )
        with self.assertRaises(ValidationError):
            validate_template_definition(version)

    def test_sourced_field_is_read_only_and_cannot_be_custom_required(self):
        version = _version(fields=[{
            'code': 'recipient',
            'source': 'participant:recipient',
            'required': True,
        }])
        with self.assertRaises(ValidationError):
            validate_template_definition(version)


class TemplateValueValidationTests(SimpleTestCase):
    def setUp(self):
        self.version = _version(
            fields=[
                {
                    'code': 'archive_reference',
                    'label': 'Arhivska oznaka',
                    'type': 'string',
                    'required': True,
                },
                {
                    'code': 'document_kind',
                    'label': 'Vrsta dokumenta',
                    'type': 'choice',
                    'choices': ['izvadak', 'potvrda'],
                },
                {
                    'code': 'received_on',
                    'label': 'Zaprimljeno',
                    'type': 'date',
                },
                {
                    'code': 'recipient',
                    'source': 'participant:recipient',
                },
            ],
            validation={
                'properties': {
                    'archive_reference': {
                        'minLength': 3,
                        'pattern': r'^[A-Z]+-\d+$',
                    },
                },
            },
        )

    def test_required_type_choice_date_and_pattern_are_server_validated(self):
        with self.assertRaises(ValidationError):
            validate_custom_values(self.version, {})
        with self.assertRaises(ValidationError):
            validate_custom_values(self.version, {
                'archive_reference': 'pogrešno',
            })
        with self.assertRaises(ValidationError):
            validate_custom_values(self.version, {
                'archive_reference': 'AB-12',
                'document_kind': 'nepoznato',
            })
        with self.assertRaises(ValidationError):
            validate_custom_values(self.version, {
                'archive_reference': 'AB-12',
                'received_on': '2026-99-99',
            })

        validate_custom_values(self.version, {
            'archive_reference': 'AB-12',
            'document_kind': 'potvrda',
            'received_on': '2026-12-02',
        })

    def test_unknown_and_sourced_values_are_not_accepted_as_custom_payload(self):
        for field_name in ('unknown', 'recipient'):
            with self.subTest(field_name=field_name), self.assertRaises(ValidationError):
                validate_custom_values(self.version, {
                    'archive_reference': 'AB-12',
                    field_name: 'vrijednost',
                })


class SchemaDrivenFormTests(SimpleTestCase):
    def test_published_version_builds_ordered_fields_and_serializes_values(self):
        version = _version(fields=[
            {
                'code': 'received_on',
                'label': 'Zaprimljeno',
                'type': 'date',
                'order': 20,
            },
            {
                'code': 'reference',
                'label': 'Oznaka',
                'type': 'string',
                'required': True,
                'helpText': 'Prepišite oznaku s dokumenta.',
                'order': 10,
            },
            {
                'code': 'recipient',
                'source': 'participant:recipient',
                'order': 1,
            },
        ])
        form = attach_template_fields(
            forms.Form(data={
                'template__reference': 'ARH-12',
                'template__received_on': '2026-12-02',
            }),
            version,
        )

        self.assertEqual(
            form.schema_field_names,
            ['template__reference', 'template__received_on'],
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(extract_custom_values(form), {
            'reference': 'ARH-12',
            'received_on': '2026-12-02',
        })
        self.assertEqual(
            form.fields['template__reference'].help_text,
            'Prepišite oznaku s dokumenta.',
        )

    def test_cross_field_schema_errors_are_attached_to_generated_field(self):
        version = _version(
            fields=[{'code': 'reference', 'required': True}],
            validation={'properties': {'reference': {'pattern': r'^ARH-\d+$'}}},
        )
        form = attach_template_fields(
            forms.Form(data={'template__reference': 'krivo'}),
            version,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('template__reference', form.errors)

    def test_definition_payload_keeps_exact_version_and_print_rules(self):
        version = _version(
            fields=[{'code': 'reference', 'label': 'Oznaka'}],
            print_configuration={'field_order': ['reference']},
        )
        definition = template_form_definition(version)
        self.assertEqual(definition['templateVersionId'], str(version.pk))
        self.assertEqual(definition['versionNumber'], 3)
        self.assertEqual(
            definition['printConfiguration'],
            {'field_order': ['reference']},
        )


class ExactVersionBindingTests(SimpleTestCase):
    def test_existing_entry_keeps_retired_version_after_book_moves_forward(self):
        retired_version = RegisterTemplateVersion(
            id=uuid.uuid4(),
            status=RegisterTemplateVersion.Status.RETIRED,
            version_number=1,
        )
        current_version = RegisterTemplateVersion(
            id=uuid.uuid4(),
            status=RegisterTemplateVersion.Status.PUBLISHED,
            version_number=2,
        )
        book = RegisterBook(
            id=uuid.uuid4(),
            template_version=current_version,
        )
        book_year = RegisterBookYear(
            id=uuid.uuid4(),
            register_book=book,
            year=2026,
        )
        entry = RegisterEntry(
            id=uuid.uuid4(),
            register_book_year=book_year,
            template_version=retired_version,
        )

        entry._state.adding = False
        entry._validate_template_binding()

        entry._state.adding = True
        with self.assertRaises(ValidationError):
            entry._validate_template_binding()
