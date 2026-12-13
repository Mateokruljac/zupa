"""Zajednički, dvofazni import za modele u tehničkoj administraciji."""
from __future__ import annotations

import copy
import json
import logging
import os
import re
from contextvars import ContextVar
from itertools import islice

from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.http import JsonResponse
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST
from import_export import resources
from import_export.admin import ImportExportMixin

from core.admin_import_formats import (
    ConfigurableCSVFormat,
    ConfigurableJSONFormat,
    ConfigurableXLSFormat,
    ConfigurableXLSXFormat,
    ConfigurableXMLFormat,
    configured_import_format,
    detect_import_file_type,
    import_file_root_options,
)
from core.admin_import_forms import (
    MAX_IMPORT_FILE_BYTES,
    ModelMappingConfirmImportForm,
    ModelMappingImportForm,
    validate_import_mapping,
)
from core.workflow_admin import WorkflowAdminMixin
from core.scheduling_admin import SchedulingAdminMixin
from core.admin_filters import DateRangeFieldListFilter
from core.admin_readonly import ReadOnlyHistoryAdminMixin
from pastoral.admin_mixins import (
    ParishTechnicalAdminMixin,
    tenant_admin_request_allowed,
)


logger = logging.getLogger(__name__)
_IMPORT_CONTEXT = ContextVar('technical_admin_import_context', default=None)
_RESOURCE_CLASS_CACHE = {}

NON_IMPORTABLE_FIELD_NAMES = frozenset({
    'created_at',
    'updated_at',
    'last_login',
    'password',
})
IMPORT_FIELD_ALIASES = {
    # Najčešća zaglavlja iz hrvatskih župnih tablica. Eksplicitne
    # sinonime držimo uz ORM naziv kako automatsko mapiranje ne bi nagađalo
    # na temelju pojedinačnih riječi iz dužih oznaka polja.
    'given_names': ('ime', 'imena', 'ime i prezime'),
    'surname': ('prezime',),
    'birth_surname': ('rođeno prezime', 'rodno prezime', 'djevojačko prezime'),
    'date_of_birth': ('datum rođenja', 'datum rodjenja', 'rođen', 'rođena'),
    'place_of_birth': ('mjesto rođenja', 'mjesto rodjenja'),
    'sex': ('spol',),
    'email': ('e-mail', 'email adresa'),
    'phone': ('telefon', 'broj telefona', 'mobitel'),
}
PLACEHOLDER_PATTERN = re.compile(r'\{\{([^{}]+)\}\}')


def importable_model_fields(model):
    """Vrati eksplicitna ORM polja koja se smiju mapirati iz datoteke."""
    fields = []
    for field in model._meta.get_fields():
        if getattr(field, 'auto_created', False) and not getattr(field, 'primary_key', False):
            continue
        if not getattr(field, 'concrete', False) and not getattr(field, 'many_to_many', False):
            continue
        if field.name in NON_IMPORTABLE_FIELD_NAMES:
            continue
        if not getattr(field, 'editable', True) and not getattr(field, 'primary_key', False):
            continue
        fields.append(field)
    return fields


def import_field_metadata(model, *, default_values=None):
    default_values = default_values or {}
    result = []
    for field in importable_model_fields(model):
        related_model = getattr(field, 'related_model', None)
        help_parts = []
        if related_model is not None:
            help_parts.append(
                f'Vrijednost mora biti primarni ključ modela {related_model._meta.verbose_name}.'
            )
        if getattr(field, 'choices', None):
            values = ', '.join(str(value) for value, _label in field.choices)
            help_parts.append(f'Dopuštene vrijednosti: {values}.')
        if getattr(field, 'primary_key', False):
            help_parts.append('Mapirajte ID za ažuriranje; bez ID-a nastaje novi zapis.')
        lookup_fields = []
        if related_model is not None:
            for related_field in related_model._meta.get_fields():
                if not getattr(related_field, 'concrete', False):
                    continue
                if getattr(related_field, 'is_relation', False):
                    continue
                if related_field.name in NON_IMPORTABLE_FIELD_NAMES:
                    continue
                if (
                    related_field.primary_key
                    or related_field.unique
                    or related_field.name in {
                        'unified_key', 'code', 'email', 'name', 'official_name',
                        'schema_name', 'domain',
                    }
                ):
                    lookup_fields.append({
                        'name': related_field.name,
                        'label': str(related_field.verbose_name).capitalize(),
                    })
        required = not (
            getattr(field, 'blank', False)
            or getattr(field, 'null', False)
            or field.has_default()
            or getattr(field, 'primary_key', False)
        )
        result.append({
            'name': field.name,
            'label': str(field.verbose_name).capitalize(),
            'aliases': IMPORT_FIELD_ALIASES.get(field.name, ()),
            'default_value': str(default_values.get(field.name, '')),
            'required': required,
            'help': ' '.join(help_parts),
            'lookup_fields': lookup_fields,
            'default_lookup_field': (
                related_model._meta.pk.name if related_model is not None else ''
            ),
        })
    return result


def _mapped_value(expression, row, row_number, *, preserve_value=False):
    """Powapp-kompatibilna zamjena {{Stupac}} izraza vrijednostima retka."""
    exact_match = PLACEHOLDER_PATTERN.fullmatch(expression.strip())
    if preserve_value and exact_match:
        column = exact_match.group(1).strip()
        if column not in row:
            raise ValidationError(f"Redak {row_number}: stupac '{column}' nije pronađen.")
        return row[column]

    def replace(match):
        column = match.group(1).strip()
        if column not in row:
            raise ValidationError(f"Redak {row_number}: stupac '{column}' nije pronađen.")
        value = row[column]
        return '' if value is None else str(value).strip()

    return PLACEHOLDER_PATTERN.sub(replace, expression).strip()


class MappedModelResource(resources.ModelResource):
    """ModelResource koji prije validacije preimenuje mapirane izvorne stupce."""

    def __init__(
        self,
        *args,
        mapping=None,
        command_actor=None,
        command_source='admin_import',
        **kwargs,
    ):
        self.command_actor = command_actor
        self.command_source = command_source
        allowed_fields = {field.name for field in importable_model_fields(self._meta.model)}
        self.import_mapping = (
            validate_import_mapping(mapping, allowed_fields) if mapping is not None else None
        )
        super().__init__(*args, **kwargs)
        if self.import_mapping is not None:
            primary_key = self._meta.model._meta.pk.name
            if primary_key not in self.import_mapping['fields']:
                # ResourceOptions je po defaultu dijeljen na klasi. Kopija po
                # instanci sprječava da import novih redaka promijeni kasniji
                # export ili import koji ID koristi za ažuriranje.
                self._meta = copy.copy(self._meta)
                self._meta.import_id_fields = ()

    def do_instance_save(self, instance, is_create):
        """Konkretni višekanalni tokovi koriste istu domensku naredbu i u importu."""
        if instance._meta.label_lower == 'ured.publicsubmission':
            from ured.services.public_submission_commands import (
                save_public_submission,
            )

            save_public_submission(
                instance,
                actor=self.command_actor,
                source=self.command_source,
            )
            return
        super().do_instance_save(instance, is_create)

    def export_field(self, field, instance, **kwargs):
        value = super().export_field(field, instance, **kwargs)
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + value
        return value

    def before_import(self, dataset, **kwargs):
        if self.import_mapping is None:
            raise ValidationError('Definirajte mapiranje uvoza.')
        if not dataset.headers:
            raise ValidationError('U datoteci nisu pronađena zaglavlja.')

        source_headers = [str(header) for header in dataset.headers]
        source_rows = [dict(zip(source_headers, row)) for row in dataset]
        field_mapping = self.import_mapping['fields']
        output_headers = [
            field.column_name for field in self.get_import_fields()
            if field.column_name in field_mapping
        ]
        dataset.wipe()
        dataset.headers = output_headers
        first_data_row = int(self.import_mapping['file'].get('header', 0)) + 2
        for row_number, row in enumerate(source_rows, start=first_data_row):
            if all(value in (None, '') for value in row.values()):
                continue
            output_values = []
            for target_name in output_headers:
                configuration = field_mapping[target_name]
                value = _mapped_value(
                    configuration['expression'],
                    row,
                    row_number,
                    preserve_value=True,
                )
                model_field = self._meta.model._meta.get_field(target_name)
                value = self._resolve_relation_value(
                    model_field,
                    value,
                    configuration,
                    row_number,
                )
                output_values.append(value)
            dataset.append(output_values)
        if not dataset:
            raise ValidationError('U datoteci nema redaka za uvoz.')
        return super().before_import(dataset, **kwargs)

    @staticmethod
    def _resolve_relation_value(model_field, value, configuration, row_number):
        related_model = getattr(model_field, 'related_model', None)
        if related_model is None or value in (None, ''):
            return value
        lookup_field = configuration.get('lookup_field') or related_model._meta.pk.name
        try:
            lookup_model_field = related_model._meta.get_field(lookup_field)
        except Exception as exc:
            raise ValidationError(
                f"Redak {row_number}: polje '{lookup_field}' nije valjan način prepoznavanja "
                f"modela {related_model._meta.verbose_name}."
            ) from exc
        if getattr(lookup_model_field, 'is_relation', False):
            raise ValidationError(
                f"Redak {row_number}: relacijsko polje '{lookup_field}' ne može služiti za prepoznavanje."
            )

        values = value if isinstance(value, (list, tuple)) else str(value).split(',')
        resolved = []
        for raw_value in values:
            raw_value = raw_value.strip() if isinstance(raw_value, str) else raw_value
            matches = list(
                related_model._default_manager.filter(**{lookup_field: raw_value})[:2]
            )
            if not matches:
                raise ValidationError(
                    f"Redak {row_number}: {related_model._meta.verbose_name} s vrijednošću "
                    f"'{raw_value}' u polju '{lookup_field}' nije pronađen."
                )
            if len(matches) > 1:
                raise ValidationError(
                    f"Redak {row_number}: vrijednost '{raw_value}' u polju '{lookup_field}' "
                    f"nije jedinstvena za model {related_model._meta.verbose_name}."
                )
            resolved.append(str(matches[0].pk))
        if getattr(model_field, 'many_to_many', False):
            return ','.join(resolved)
        return resolved[0]


def resource_class_for_model(model):
    cached = _RESOURCE_CLASS_CACHE.get(model)
    if cached is not None:
        return cached
    field_names = tuple(field.name for field in importable_model_fields(model))
    pk_name = model._meta.pk.name
    meta = type('Meta', (), {
        'model': model,
        'fields': field_names,
        'import_id_fields': (pk_name,),
        'clean_model_instances': True,
        'skip_unchanged': True,
        'report_skipped': True,
        'use_transactions': True,
    })
    resource_class = type(
        f'{model.__name__}MappedImportResource',
        (MappedModelResource,),
        {'Meta': meta, '__module__': __name__},
    )
    _RESOURCE_CLASS_CACHE[model] = resource_class
    return resource_class


class GenericModelImportExportAdminMixin(ImportExportMixin):
    """Powapp-stil: datoteka → mapiranje → potvrda te standardni export."""

    import_template_name = 'admin/import_export/model_mapping_import.html'
    confirm_form_class = ModelMappingConfirmImportForm
    import_formats = (
        ConfigurableCSVFormat,
        ConfigurableXLSFormat,
        ConfigurableXLSXFormat,
        ConfigurableJSONFormat,
        ConfigurableXMLFormat,
    )
    import_format_types = ('CSV', 'XLS', 'XLSX', 'JSON', 'XML')
    _preserve_delete_permission = False

    @staticmethod
    def _is_active_staff(request):
        return tenant_admin_request_allowed(request)

    def has_module_permission(self, request):
        return self._is_active_staff(request)

    def has_view_permission(self, request, obj=None):
        return self._is_active_staff(request)

    def has_add_permission(self, request):
        return self._is_active_staff(request)

    def has_change_permission(self, request, obj=None):
        return self._is_active_staff(request)

    def has_delete_permission(self, request, obj=None):
        if self._preserve_delete_permission:
            return super().has_delete_permission(request, obj)
        return self._is_active_staff(request)

    def get_import_resource_classes(self, request):
        return [resource_class_for_model(self.model)]

    def get_export_resource_classes(self, request):
        return [resource_class_for_model(self.model)]

    def get_import_formats(self):
        context = _IMPORT_CONTEXT.get()
        if not context:
            return list(self.import_formats)
        settings = context.get('file', {})
        return [
            configured_import_format(file_type, settings)
            for file_type in self.import_format_types
        ]

    def get_import_resource_kwargs(self, request, **kwargs):
        resource_kwargs = super().get_import_resource_kwargs(request, **kwargs)
        resource_kwargs.update({
            'command_actor': getattr(request, 'user', None),
            'command_source': 'admin_import',
        })
        form = kwargs.get('form')
        mapping = None
        if form is not None and getattr(form, 'is_bound', False):
            if not getattr(form, 'cleaned_data', None):
                form.is_valid()
            mapping = getattr(form, 'cleaned_data', {}).get('mapping')
        if mapping is None:
            mapping = _IMPORT_CONTEXT.get()
        if mapping:
            resource_kwargs['mapping'] = mapping
        return resource_kwargs

    def get_confirm_form_kwargs(self, request, import_form=None):
        kwargs = super().get_confirm_form_kwargs(request, import_form)
        kwargs['allowed_fields'] = {
            field.name for field in importable_model_fields(self.model)
        }
        return kwargs

    def _new_mapping_form(self, *args, **kwargs):
        kwargs['allowed_fields'] = {
            field.name for field in importable_model_fields(self.model)
        }
        return ModelMappingImportForm(*args, **kwargs)

    def get_default_import_values(self, request):
        """Vrati tenant-sigurne konstante koje se mogu unaprijed mapirati."""
        try:
            parish_field = self.model._meta.get_field('parish')
        except Exception:
            return {}
        related_model = getattr(parish_field, 'related_model', None)
        if related_model is None or related_model._meta.label_lower != 'pastoral.parish':
            return {}
        parish = related_model._default_manager.order_by('pk').first()
        return {'parish': parish.pk} if parish is not None else {}

    def _import_page_context(self, request, form, **extra_context):
        context = self.admin_site.each_context(request)
        context.update({
            'title': f'Uvoz — {self.model._meta.verbose_name_plural}',
            'form': form,
            'opts': self.model._meta,
            'media': self.media + form.media,
            'fields_list': [],
            'import_error_display': self.import_error_display,
            'inspect_url': reverse(
                f'admin:{self.model._meta.app_label}_{self.model._meta.model_name}_inspect_import'
            ),
            'import_fields': import_field_metadata(
                self.model,
                default_values=self.get_default_import_values(request),
            ),
            **extra_context,
        })
        request.current_app = self.admin_site.name
        return context

    def _render_import_page(self, request, form, **extra_context):
        return TemplateResponse(
            request,
            [self.import_template_name],
            self._import_page_context(request, form, **extra_context),
        )

    @staticmethod
    def _file_settings(file_type, request):
        return {
            'type': file_type,
            'encoding': (
                'utf-8-sig' if file_type == 'JSON'
                else 'utf-8' if file_type == 'XML'
                else request.POST.get('encoding', 'cp1250')
            ),
            'column_separator': request.POST.get('column_separator') or ';',
            'header': request.POST.get('header', '0'),
            'root': request.POST.get('root') or '$',
        }

    @classmethod
    def _inspect_file(cls, uploaded_file, file_type, file_settings):
        content = uploaded_file.read()
        uploaded_file.seek(0)
        roots = import_file_root_options(
            file_type,
            content,
            file_settings['encoding'],
        )
        if roots:
            if file_settings['root'] not in roots:
                file_settings['root'] = roots[0]
        elif file_type in {'JSON', 'XML'}:
            raise ValidationError('U datoteci nije pronađen root s retcima podataka.')
        dataset = configured_import_format(file_type, file_settings)().create_dataset(content)
        if not dataset.headers:
            raise ValidationError('U datoteci nisu pronađeni stupci.')
        return dataset, roots

    @method_decorator(require_POST)
    def inspect_import_file(self, request):
        if not self.has_import_permission(request):
            raise PermissionDenied
        uploaded_file = request.FILES.get('import_file')
        if uploaded_file is None:
            return JsonResponse({'error': 'Odaberite datoteku.'}, status=400)
        if uploaded_file.size > MAX_IMPORT_FILE_BYTES:
            return JsonResponse(
                {'error': 'Datoteka smije imati najviše 5 MB.'},
                status=400,
            )
        try:
            file_type = detect_import_file_type(uploaded_file.name)
            file_settings = self._file_settings(file_type, request)
            dataset, roots = self._inspect_file(uploaded_file, file_type, file_settings)
        except (ValidationError, ValueError, UnicodeError) as exc:
            return JsonResponse({'error': '; '.join(exc.messages)}, status=400)
        except Exception as exc:
            logger.exception('Neuspjelo čitanje import datoteke za %s', self.model._meta.label)
            return JsonResponse(
                {'error': 'Datoteku nije moguće sigurno pročitati.'}, status=400,
            )
        sample_rows = [
            ['' if value is None else str(value) for value in row]
            for row in islice(dataset, 5)
        ]
        return JsonResponse({
            'file_type': file_type,
            'settings': file_settings,
            'columns': [str(column) for column in dataset.headers],
            'sample_rows': sample_rows,
            'roots': [{'value': root, 'label': root} for root in roots],
        })

    def _rebuild_mapping_preview(self, request):
        form = self._new_mapping_form(request.POST, request.FILES)
        if not form.is_valid():
            return self._render_import_page(request, form)
        data = form.cleaned_data
        mapping = data['mapping']
        token = _IMPORT_CONTEXT.set(mapping)
        tmp_storage = None
        source_columns = []
        try:
            formats = self.get_import_formats()
            file_type = detect_import_file_type(data['import_file'].name)
            format_index = self.import_format_types.index(file_type)
            input_format = formats[format_index]()
            tmp_storage = self.write_to_tmp_storage(data['import_file'], input_format)
            dataset = input_format.create_dataset(tmp_storage.read())
            source_columns = [str(column) for column in dataset.headers]
            resource = self.choose_import_resource_class(form, request)(
                **self.get_import_resource_kwargs(request, form=form)
            )
            result = resource.import_data(
                dataset,
                dry_run=True,
                raise_errors=False,
                file_name=data['import_file'].name,
                user=request.user,
            )
        except Exception as exc:
            logger.exception('Neuspjela priprema importa za %s', self.model._meta.label)
            form.add_error(None, 'Nije moguće sigurno pripremiti pregled uvoza.')
            if tmp_storage is not None:
                tmp_storage.remove()
            return self._render_import_page(
                request, form, source_columns=source_columns,
            )
        finally:
            _IMPORT_CONTEXT.reset(token)

        context = {
            'result': result,
            'source_columns': source_columns,
            'fields_list': [(
                resource.get_display_name(),
                [field.column_name for field in resource.get_user_visible_fields()],
            )],
        }
        if not result.has_errors() and not result.has_validation_errors():
            initial = {
                'import_file_name': os.path.basename(tmp_storage.name),
                'original_file_name': data['import_file'].name,
                'format': str(format_index),
                'resource': data.get('resource', '0'),
                'mapping': mapping,
            }
            confirm_kwargs = self.get_confirm_form_kwargs(request)
            confirm_kwargs.update({'data': None, 'files': None, 'initial': initial})
            context['confirm_form'] = self.get_confirm_form_class(request)(**confirm_kwargs)
        else:
            tmp_storage.remove()
        return self._render_import_page(request, form, **context)

    def import_action(self, request, **kwargs):
        if not self.has_import_permission(request):
            raise PermissionDenied
        if request.method == 'POST':
            return self._rebuild_mapping_preview(request)
        return self._render_import_page(request, self._new_mapping_form())

    @method_decorator(require_POST)
    def process_import(self, request, **kwargs):
        token = None
        try:
            raw_mapping = json.loads(request.POST.get('mapping', ''))
            allowed = {field.name for field in importable_model_fields(self.model)}
            mapping = validate_import_mapping(raw_mapping, allowed)
            token = _IMPORT_CONTEXT.set(mapping)
            return super().process_import(request, **kwargs)
        except (json.JSONDecodeError, ValidationError):
            return super().process_import(request, **kwargs)
        finally:
            if token is not None:
                _IMPORT_CONTEXT.reset(token)

    def has_import_permission(self, request):
        return self.has_add_permission(request)

    def has_export_permission(self, request):
        return self.has_view_or_change_permission(request)

    def get_urls(self):
        opts = self.model._meta
        return [
            path(
                'import/inspect/',
                self.admin_site.admin_view(self.inspect_import_file),
                name=f'{opts.app_label}_{opts.model_name}_inspect_import',
            ),
            *super().get_urls(),
        ]


def default_admin_search_fields(model):
    """Razuman standardni search za modele bez vlastite admin konfiguracije."""
    preferred_names = (
        'name', 'title', 'official_name', 'given_names', 'surname',
        'birth_surname', 'email', 'code', 'slug', 'description', 'domain',
    )
    text_fields = {
        field.name: field
        for field in model._meta.get_fields()
        if getattr(field, 'concrete', False)
        and not getattr(field, 'is_relation', False)
        and isinstance(field, (models.CharField, models.TextField, models.EmailField))
    }
    ordered = [name for name in preferred_names if name in text_fields]
    ordered.extend(name for name in text_fields if name not in ordered)
    return tuple(ordered[:6])


def default_admin_list_filter(model):
    """Standardni filteri za izbore, statusna i datumska polja."""
    filters = []
    for field in model._meta.get_fields():
        if (
            not getattr(field, 'concrete', False)
            or getattr(field, 'is_relation', False)
            or getattr(field, 'primary_key', False)
        ):
            continue
        if isinstance(field, (models.DateField, models.DateTimeField)):
            filters.append((field.name, DateRangeFieldListFilter))
        elif getattr(field, 'choices', None) or isinstance(field, models.BooleanField):
            filters.append(field.name)
    return tuple(filters[:6])


def default_admin_autocomplete_fields(model, *, admin_site=admin.site):
    """Relacije generičkog admina prebaci na autocomplete kad je cilj pretraživ."""
    fields = []
    supported_relations = (models.ForeignKey, models.OneToOneField, models.ManyToManyField)
    for field in model._meta.get_fields():
        if (
            not isinstance(field, supported_relations)
            or getattr(field, 'auto_created', False)
            or not getattr(field, 'editable', True)
        ):
            continue
        related_admin = admin_site._registry.get(field.remote_field.model)
        if related_admin is not None and related_admin.search_fields:
            fields.append(field.name)
    return tuple(fields)


def _refresh_default_admin_autocomplete_fields(admin_site):
    """Osvježi generičke admine nakon registracije novih povezanih modela."""
    for model, model_admin in admin_site._registry.items():
        if getattr(model_admin, '_uses_default_autocomplete_fields', False):
            model_admin.autocomplete_fields = default_admin_autocomplete_fields(
                model,
                admin_site=admin_site,
            )


def enable_model_import_export(model, *, admin_site=admin.site):
    """Registriraj model ili dodaj zajednički Powapp import/export."""
    current = admin_site._registry.get(model)
    if current and isinstance(current, GenericModelImportExportAdminMixin):
        return
    if current:
        current_class = type(current)
        admin_site.unregister(model)
        attributes = {
            '__module__': current_class.__module__,
            'read_only_history': getattr(
                current_class,
                'read_only_history',
                False,
            ),
            '_preserve_delete_permission': (
                current_class.has_delete_permission
                is not admin.ModelAdmin.has_delete_permission
            ),
        }
        if not current_class.search_fields:
            attributes['search_fields'] = default_admin_search_fields(model)
        if not current_class.list_filter:
            attributes['list_filter'] = default_admin_list_filter(model)
        import_admin_class = type(
            f'ImportExport{current_class.__name__}',
            (
                ReadOnlyHistoryAdminMixin,
                SchedulingAdminMixin,
                WorkflowAdminMixin,
                GenericModelImportExportAdminMixin,
                current_class,
            ),
            attributes,
        )
    else:
        import_admin_class = type(
            f'{model.__name__}TechnicalAdmin',
            (
                ReadOnlyHistoryAdminMixin,
                SchedulingAdminMixin,
                WorkflowAdminMixin,
                GenericModelImportExportAdminMixin,
                ParishTechnicalAdminMixin,
                admin.ModelAdmin,
            ),
            {
                '__module__': model.__module__,
                'search_fields': default_admin_search_fields(model),
                'list_filter': default_admin_list_filter(model),
                '_uses_default_autocomplete_fields': True,
            },
        )
    admin_site.register(model, import_admin_class)
    _refresh_default_admin_autocomplete_fields(admin_site)


def enable_app_model_import_export(
    *models,
    excluded=(),
    admin_site=admin.site,
):
    excluded = set(excluded)
    for model in models:
        if model not in excluded and not model._meta.abstract and not model._meta.proxy:
            enable_model_import_export(model, admin_site=admin_site)


# Kompatibilni nazivi za eventualne interne ili izvanrepozitorijske pozivatelje.
GenericModelImportAdminMixin = GenericModelImportExportAdminMixin
enable_model_import = enable_model_import_export
enable_app_model_imports = enable_app_model_import_export
