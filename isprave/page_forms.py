"""Priprema formi za matične knjige."""
from __future__ import annotations

from typing import TYPE_CHECKING

from django import forms

from isprave.forms import BaptismRegistryForm, FuneralRegistryForm, MarriageRegistryForm, RegistryBookForm, RegistryRecordForm
from isprave.models import RegisterTemplateVersion
from isprave.services.template_schema import (
    attach_template_fields,
    editable_field_definitions,
    template_form_definition,
    template_version_for_register_book,
)

if TYPE_CHECKING:
    from pastoral.services.data import ParishDataService

ISPRAVE_PAGE_SLUGS = frozenset({'potvrde', 'maticne-knjige'})


def attach_registry_book_forms(
    request,
    parish_data_service: ParishDataService,
    page_context: dict,
) -> None:
    page_context['book_form'] = RegistryBookForm()
    selected_registry_book = page_context.get('selected_registry_book_view')
    selected_registry_year = page_context.get('selected_registry_year')
    if selected_registry_book and selected_registry_year:
        registry_type = selected_registry_book.get('type', 'ostalo')
        template_version = template_version_for_register_book(
            parish_data_service.parish,
            selected_registry_book.get('id'),
        )
        if registry_type == 'krštenja':
            registry_record_form = BaptismRegistryForm(
                selected_year=selected_registry_year,
            )
        elif registry_type == 'vjenčanja':
            registry_record_form = MarriageRegistryForm(
                selected_year=selected_registry_year,
            )
        elif registry_type == 'umrli':
            registry_record_form = FuneralRegistryForm(
                selected_year=selected_registry_year,
            )
        else:
            registry_record_form = RegistryRecordForm(
                registry_type=registry_type,
                selected_year=selected_registry_year,
            )
        page_context['registry_record_form'] = attach_template_fields(
            registry_record_form,
            template_version,
        )
        if template_version and template_version.status in {'published', 'retired'}:
            page_context['template_form_definition'] = template_form_definition(
                template_version
            )
        version_ids = {
            str(record.get('template_version_id') or '')
            for record in page_context.get('registry_records', [])
            if record.get('template_version_id')
        }
        versions_by_id = {
            str(version.pk): version
            for version in RegisterTemplateVersion.objects.filter(pk__in=version_ids)
        }
        for record in page_context.get('registry_records', []):
            values = dict(record.get('template_values') or {})
            record_template_version = versions_by_id.get(
                str(record.get('template_version_id') or '')
            ) or template_version
            record_definitions = (
                editable_field_definitions(record_template_version)
                if record_template_version
                and record_template_version.status in {'published', 'retired'}
                else []
            )
            if record_template_version and record_template_version.status in {
                'published', 'retired',
            }:
                record['template_form_definition'] = template_form_definition(
                    record_template_version
                )
            if record.get('edit_form') is not None:
                attach_template_fields(
                    record['edit_form'],
                    record_template_version,
                    initial_values=values,
                )
            else:
                schema_form = attach_template_fields(
                    forms.Form(),
                    record_template_version,
                    initial_values=values,
                )
                record['schema_fields'] = schema_form.schema_fields
            for definition in record_definitions:
                if definition['code'] in values:
                    record.setdefault('details', []).append({
                        'label': definition['label'],
                        'value': values[definition['code']],
                        'is_date': definition['type'] == 'date',
                    })
    selected_book_id = request.GET.get('book')
    if not selected_book_id:
        return

    selected_book = next(
        (
            registry_book
            for registry_book in parish_data_service.load().get(
                'registryBooks',
                [],
            )
            if registry_book.get('id') == selected_book_id
        ),
        None,
    )
    if not selected_book:
        return
    page_context['selected_book'] = selected_book
    page_context['book_form'] = RegistryBookForm(initial={
        'title': selected_book.get('title', ''),
        'book_type': selected_book.get('type', 'krštenja'),
        'location': selected_book.get('location', ''),
        'last_entry': selected_book.get('lastEntry') or None,
        'last_no': selected_book.get('lastNo', ''),
        'custodian': selected_book.get('custodian', ''),
        'status': selected_book.get('status', 'u župi'),
        'notes': selected_book.get('notes', ''),
    })


def attach_isprave_forms(
    request,
    page_slug: str,
    parish_data_service: ParishDataService,
    page_context: dict,
) -> bool:
    if page_slug == 'maticne-knjige':
        attach_registry_book_forms(
            request,
            parish_data_service,
            page_context,
        )
        return True
    if page_slug == 'potvrde':
        return True
    return False
