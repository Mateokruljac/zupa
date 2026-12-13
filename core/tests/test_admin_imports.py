import json
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import get_template
from django.test import SimpleTestCase
from django.test.client import RequestFactory
from django.urls import reverse
from tablib import Dataset
from import_export.forms import SelectableFieldsExportForm

from django_multitenant.admin_sites import control_plane_admin_site
from django_multitenant.models import Domain, Tenant
from core.admin_import_formats import (
    ConfigurableCSVFormat,
    configured_import_format,
    detect_import_file_type,
)
from core.admin_import_forms import validate_import_mapping
from core.admin_filters import DateRangeFieldListFilter
from core.models import WorkflowAuditEvent
from core.admin_imports import (
    _IMPORT_CONTEXT,
    GenericModelImportExportAdminMixin,
    import_field_metadata,
    importable_model_fields,
    resource_class_for_model,
)
from liturgija.models import LiturgicalCalendarEntry
from isprave.models import RegistryAuditEvent
from pastoral.models import OtpChallenge, ParishMembership, User
from sakramenti.models import (
    BaptismDetailsHistory,
    FuneralDetailsHistory,
    MarriageDetailsHistory,
    SacramentalEvent,
)
from ured.models import ParishCalendarEvent, PublicSubmission
from zupa_vjernici.models import EcclesiasticalJurisdiction, Person


PROJECT_APP_LABELS = {
    'core',
    'pastoral',
    'django_multitenant',
    'zupa_vjernici',
    'sakramenti',
    'financije',
    'isprave',
    'ured',
    'liturgija',
}
EXCLUDED_GENERIC_ADMIN_MODELS = {
    LiturgicalCalendarEntry,
    ParishCalendarEvent,
    OtpChallenge,
    ParishMembership,
    User,
}


class AdminImportFormatTests(SimpleTestCase):
    def test_supported_extension_detection(self):
        self.assertEqual(detect_import_file_type('vjernici.CSV'), 'CSV')
        self.assertEqual(detect_import_file_type('podaci.xlsx'), 'XLSX')
        with self.assertRaises(ValidationError):
            detect_import_file_type('podaci.pdf')

    def test_configurable_csv_header_and_separator(self):
        format_class = configured_import_format('CSV', {
            'encoding': 'utf-8',
            'column_separator': ';',
            'header': 1,
        })
        dataset = format_class().create_dataset(
            b'Izvjestaj;;\nIme;Prezime;\nAna;Anic;\n'
        )
        self.assertEqual(dataset.headers[:2], ['Ime', 'Prezime'])
        self.assertEqual(dataset[0][:2], ('Ana', 'Anic'))

    def test_mapping_allows_reusing_columns_in_expressions(self):
        mapping = {
            'file': {
                'type': 'CSV', 'encoding': 'utf-8',
                'column_separator': ';', 'header': 0, 'root': '$',
            },
            'fields': {
                'first_name': {'expression': '{{Ime}}'},
                'last_name': {'expression': '{{Ime}} - obitelj'},
            },
        }
        cleaned = validate_import_mapping(mapping, {'first_name', 'last_name'})
        self.assertEqual(cleaned['fields']['first_name']['expression'], '{{Ime}}')

    def test_csv_preview_does_not_initialize_unselected_optional_formats(self):
        model_admin = admin.site._registry[Person]
        token = _IMPORT_CONTEXT.set({
            'file': {
                'type': 'CSV', 'encoding': 'utf-8',
                'column_separator': ',', 'header': 0, 'root': '$',
            },
            'fields': {'given_names': {'expression': '{{Ime}}'}},
        })
        try:
            formats = model_admin.get_import_formats()
        finally:
            _IMPORT_CONTEXT.reset(token)
        self.assertEqual(len(formats), 5)
        self.assertTrue(issubclass(formats[0], ConfigurableCSVFormat))
        self.assertTrue(formats[0]().can_import())


class AdminImportExportRegistrationTests(SimpleTestCase):
    def _staff_request(self, path='/admin/'):
        request = RequestFactory().get(path)
        request.user = SimpleNamespace(
            is_active=True,
            is_staff=True,
            has_perm=lambda *args, **kwargs: True,
        )
        request.tenant_context = SimpleNamespace(role='zupnik')
        return request

    def test_admin_interface_and_default_django_templates_are_used(self):
        base_origin = get_template('admin/base.html').origin.name.replace('\\', '/')
        self.assertIn('/django/contrib/admin/templates/admin/base.html', base_origin)
        base_site_origin = get_template('admin/base_site.html').origin.name.replace('\\', '/')
        self.assertIn('/admin_interface/templates/admin/base_site.html', base_site_origin)
        change_list_origin = get_template('admin/change_list.html').origin.name.replace('\\', '/')
        self.assertIn('/admin_interface/templates/admin/change_list.html', change_list_origin)

        project_templates = str(settings.BASE_DIR / 'templates').replace('\\', '/')
        for template_name in ('admin/nav_sidebar.html',):
            with self.subTest(template=template_name):
                origin = get_template(template_name).origin.name.replace('\\', '/')
                self.assertFalse(origin.startswith(project_templates + '/admin/'))

        index_origin = get_template('admin/index.html').origin.name.replace('\\', '/')
        self.assertTrue(index_origin.startswith(project_templates + '/admin/'))
        self.assertIn(
            'pastoral-admin-intro',
            get_template('admin/index.html').template.source,
        )
        self.assertIn(
            'technical_admin_theme.primary_color',
            get_template('admin/index.html').template.source,
        )
        dashboard_apps = get_template(
            'admin/includes/reordered_app_list.html'
        ).template.source
        self.assertIn('{% for app in available_apps %}', dashboard_apps)
        self.assertIn('{% for model in app.models %}', dashboard_apps)
        self.assertNotIn('get_admin_reorder_groups', dashboard_apps)

        app_list = get_template('admin/app_list.html').template.source
        self.assertIn('technical_admin_theme.primary_color', app_list)
        self.assertNotIn('background: #008000', app_list)

    def test_generic_admin_has_default_search_filters_pagination_and_bulk_action(self):
        model_admin = admin.site._registry[Person]
        request = self._staff_request('/admin/zupa_vjernici/person/')

        self.assertIn('given_names', model_admin.search_fields)
        self.assertIn('sex', model_admin.list_filter)
        self.assertEqual(model_admin.list_per_page, 100)
        self.assertIn('delete_selected', model_admin.get_actions(request))

    def test_generic_admin_uses_autocomplete_for_searchable_relations(self):
        model_admin = admin.site._registry[SacramentalEvent]

        self.assertIn('parish', model_admin.autocomplete_fields)
        self.assertIn('minister', model_admin.autocomplete_fields)
        self.assertIn('previous_event', model_admin.autocomplete_fields)

    def test_date_range_filter_keeps_existing_admin_query_parameters(self):
        template = get_template('admin/date_range_filter.html').template.source
        self.assertIn('type="date"', template)
        self.assertIn('spec.other_parameters', template)

        history_admin = admin.site._registry[BaptismDetailsHistory]
        self.assertIn(
            ('created_at', DateRangeFieldListFilter),
            history_admin.list_filter,
        )
        request = RequestFactory().get('/admin/', {
            'created_at__date__gte': '2026-01-01',
            'created_at__date__lte': '2026-01-31',
            'change_type': 'created',
        })
        params = {key: request.GET.getlist(key) for key in request.GET}
        date_filter = DateRangeFieldListFilter(
            BaptismDetailsHistory._meta.get_field('created_at'),
            request,
            params,
            BaptismDetailsHistory,
            history_admin,
            'created_at',
        )
        self.assertEqual(
            date_filter.used_parameters,
            {
                'created_at__date__gte': ['2026-01-01'],
                'created_at__date__lte': ['2026-01-31'],
            },
        )
        self.assertEqual(
            date_filter.other_parameters,
            (('change_type', 'created'),),
        )

    def test_history_admin_is_view_and_export_only(self):
        request = self._staff_request(
            '/admin/sakramenti/baptismdetailshistory/'
        )
        history_models = (
            WorkflowAuditEvent,
            RegistryAuditEvent,
            BaptismDetailsHistory,
            MarriageDetailsHistory,
            FuneralDetailsHistory,
        )

        for model in history_models:
            with self.subTest(model=model._meta.label):
                model_admin = admin.site._registry[model]
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))
                self.assertFalse(model_admin.has_import_permission(request))
                self.assertTrue(model_admin.has_view_permission(request))
                self.assertTrue(model_admin.has_export_permission(request))
                self.assertEqual(
                    set(model_admin.get_readonly_fields(request)),
                    {field.name for field in model._meta.fields},
                )
                self.assertNotIn(
                    'delete_selected',
                    model_admin.get_actions(request),
                )

    def test_public_submission_admin_and_import_use_domain_command(self):
        request = self._staff_request('/admin/ured/publicsubmission/add/')
        submission = PublicSubmission()
        model_admin = admin.site._registry[PublicSubmission]

        with patch('ured.admin.save_public_submission') as admin_command:
            model_admin.save_model(request, submission, form=None, change=False)
        admin_command.assert_called_once_with(
            submission,
            actor=request.user,
            source='django_admin',
        )

        resource = resource_class_for_model(PublicSubmission)(
            command_actor=request.user,
            command_source='admin_import',
        )
        with patch(
            'ured.services.public_submission_commands.save_public_submission'
        ) as import_command:
            resource.do_instance_save(submission, is_create=True)
        import_command.assert_called_once_with(
            submission,
            actor=request.user,
            source='admin_import',
        )

    def test_protected_reference_keeps_delete_action_disabled(self):
        model_admin = admin.site._registry[EcclesiasticalJurisdiction]
        request = self._staff_request(
            '/admin/zupa_vjernici/ecclesiasticaljurisdiction/'
        )

        self.assertNotIn('delete_selected', model_admin.get_actions(request))

    def test_export_uses_powapp_compatible_html_css_and_javascript(self):
        template = get_template('admin/import_export/export.html')
        origin = template.origin.name.replace('\\', '/')
        project_templates = str(settings.BASE_DIR / 'templates').replace('\\', '/')

        self.assertTrue(origin.startswith(project_templates + '/admin/'))
        self.assertIn('{{ form.media }}', template.template.source)
        self.assertIn('selectable-field-export-row', template.template.source)
        self.assertIn('onSelectToggleChange(event)', template.template.source)

        project_static = str(settings.BASE_DIR / 'static').replace('\\', '/')
        for asset in (
            'import_export/export.css',
            'import_export/export_selectable_fields.js',
        ):
            with self.subTest(asset=asset):
                resolved = finders.find(asset).replace('\\', '/')
                self.assertTrue(resolved.startswith(project_static + '/'))

        model_admin = admin.site._registry[Person]
        self.assertIs(model_admin.get_export_form_class(), SelectableFieldsExportForm)

    def test_import_uses_powapp_compatible_html_css_and_javascript(self):
        template = get_template('admin/import_export/import.html')
        origin = template.origin.name.replace('\\', '/')
        project_templates = str(settings.BASE_DIR / 'templates').replace('\\', '/')

        self.assertTrue(origin.startswith(project_templates + '/admin/'))
        self.assertIn('import_export/import.css', template.template.source)
        self.assertIn('{{ form.media }}', template.template.source)
        self.assertIn('table class="import-preview"', template.template.source)

        mapping_template = get_template(
            'admin/import_export/model_mapping_import.html'
        ).template.source
        self.assertIn('document.addEventListener("DOMContentLoaded"', mapping_template)
        self.assertIn('fetch(fieldset.dataset.inspectUrl', mapping_template)
        self.assertIn('id="model-import-preview"', mapping_template)
        self.assertIn('model_mapping_import.css', mapping_template)
        self.assertIn('class="model-import-mapping-grid"', mapping_template)

        project_static = str(settings.BASE_DIR / 'static').replace('\\', '/')
        for asset in (
            'import_export/import.css',
            'import_export/guess_format.js',
            'import_export/model_mapping_import.css',
        ):
            with self.subTest(asset=asset):
                resolved = finders.find(asset).replace('\\', '/')
                self.assertTrue(resolved.startswith(project_static + '/'))

        model_admin = admin.site._registry[Person]
        form = model_admin._new_mapping_form()
        self.assertIn('import_export/guess_format.js', form.media._js)

    def test_import_template_uses_django_safe_placeholder_builder(self):
        template = get_template('admin/import_export/model_mapping_import.html')
        source = template.template.source
        self.assertIn('function placeholder(column)', source)
        self.assertIn('"\\u007b\\u007b" + column + "\\u007d\\u007d"', source)
        self.assertNotIn('"{{" + selected + "}}"', source)

    def test_every_non_sensitive_project_model_has_import_export_admin(self):
        for model in apps.get_models():
            if model._meta.app_label not in PROJECT_APP_LABELS:
                continue
            if model in EXCLUDED_GENERIC_ADMIN_MODELS:
                continue
            with self.subTest(model=model._meta.label):
                admin_site = (
                    control_plane_admin_site
                    if model in {Tenant, Domain}
                    else admin.site
                )
                self.assertIn(model, admin_site._registry)
                self.assertIsInstance(
                    admin_site._registry[model],
                    GenericModelImportExportAdminMixin,
                )

    def test_calendar_models_do_not_get_generic_import(self):
        liturgical_admin = admin.site._registry[LiturgicalCalendarEntry]
        self.assertNotIsInstance(
            liturgical_admin,
            GenericModelImportExportAdminMixin,
        )
        self.assertNotIn(ParishCalendarEvent, admin.site._registry)

    def test_import_export_and_inspect_urls_are_registered(self):
        self.assertEqual(
            reverse('admin:zupa_vjernici_person_import'),
            '/admin/zupa_vjernici/person/import/',
        )
        self.assertEqual(
            reverse('admin:zupa_vjernici_person_inspect_import'),
            '/admin/zupa_vjernici/person/import/inspect/',
        )
        self.assertEqual(
            reverse('admin:zupa_vjernici_person_export'),
            '/admin/zupa_vjernici/person/export/',
        )

    def test_import_and_export_share_the_model_resource(self):
        model_admin = admin.site._registry[Person]
        request = RequestFactory().get('/admin/zupa_vjernici/person/')

        self.assertEqual(
            model_admin.get_import_resource_classes(request),
            model_admin.get_export_resource_classes(request),
        )

    def test_export_neutralizes_spreadsheet_formula_prefixes(self):
        resource = resource_class_for_model(Person)()
        person = Person(given_names='=HYPERLINK("https://example.invalid")')

        exported = resource.export_field(resource.fields['given_names'], person)

        self.assertTrue(exported.startswith("'="))

    def test_inspect_endpoint_returns_columns_and_sample_rows(self):
        request = RequestFactory().post(
            '/admin/zupa_vjernici/person/import/inspect/',
            {
                'encoding': 'utf-8',
                'column_separator': ';',
                'header': '0',
                'import_file': SimpleUploadedFile(
                    'osobe.csv',
                    'Ime;Prezime\nAna;Anić\n'.encode('utf-8'),
                    content_type='text/csv',
                ),
            },
        )
        request.user = SimpleNamespace(is_active=True, is_staff=True)
        request.tenant_context = SimpleNamespace(role='zupnik')
        response = admin.site._registry[Person].inspect_import_file(request)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['columns'], ['Ime', 'Prezime'])
        self.assertEqual(payload['sample_rows'], [['Ana', 'Anić']])

    def test_resource_maps_source_headers_to_model_fields(self):
        resource = resource_class_for_model(Person)(mapping={
            'file': {
                'type': 'CSV', 'encoding': 'utf-8', 'column_separator': ';',
                'header': 0, 'root': '$',
            },
            'fields': {
                'given_names': {'expression': '{{Ime}}'},
                'surname': {'expression': '{{Prezime}} - {{Ime}}'},
            },
        })
        dataset = Dataset(headers=['Ime', 'Prezime', 'Višak'])
        dataset.append(['Ana', 'Anić', 'ignoriraj'])
        resource.before_import(dataset)
        self.assertEqual(dataset.headers, ['given_names', 'surname'])
        self.assertEqual(dataset[0], ('Ana', 'Anić - Ana'))

    def test_resource_keeps_foreign_key_column_name_in_transformed_dataset(self):
        resource = resource_class_for_model(Person)(mapping={
            'file': {
                'type': 'CSV', 'encoding': 'utf-8', 'column_separator': ';',
                'header': 0, 'root': '$',
            },
            'fields': {
                'parish': {'expression': '{{Župa}}', 'lookup_field': 'id'},
                'given_names': {'expression': '{{Ime}}'},
            },
        })
        dataset = Dataset(headers=['Župa', 'Ime'])
        dataset.append(['', 'Ana'])

        resource.before_import(dataset)

        self.assertEqual(dataset.headers, ['parish', 'given_names'])
        self.assertEqual(dataset[0], ('', 'Ana'))

    def test_resource_allows_new_rows_without_id_but_keeps_id_for_updates(self):
        file_settings = {
            'type': 'CSV', 'encoding': 'utf-8', 'column_separator': ';',
            'header': 0, 'root': '$',
        }
        new_rows_resource = resource_class_for_model(Person)(mapping={
            'file': file_settings,
            'fields': {'given_names': {'expression': '{{Ime}}'}},
        })
        update_resource = resource_class_for_model(Person)(mapping={
            'file': file_settings,
            'fields': {
                'id': {'expression': '{{ID}}'},
                'given_names': {'expression': '{{Ime}}'},
            },
        })
        export_resource = resource_class_for_model(Person)()

        self.assertEqual(new_rows_resource._meta.import_id_fields, ())
        self.assertEqual(update_resource._meta.import_id_fields, ('id',))
        self.assertEqual(export_resource._meta.import_id_fields, ('id',))

    def test_person_metadata_supports_common_croatian_headers_and_parish_default(self):
        metadata = {
            field['name']: field
            for field in import_field_metadata(Person, default_values={'parish': 17})
        }
        self.assertIn('ime', metadata['given_names']['aliases'])
        self.assertIn('prezime', metadata['surname']['aliases'])
        self.assertEqual(metadata['parish']['default_value'], '17')

    def test_sensitive_and_generated_fields_are_not_importable(self):
        user_model = apps.get_model('django_multitenant', 'User')
        names = {field.name for field in importable_model_fields(user_model)}
        self.assertNotIn('password', names)
        self.assertNotIn('last_login', names)
        self.assertNotIn('created_at', names)
        self.assertNotIn('updated_at', names)
