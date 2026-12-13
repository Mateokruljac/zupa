"""Forme dvofaznog generičkog uvoza za tehničku administraciju."""
from __future__ import annotations

import codecs
import re

from django import forms
from django.core.exceptions import ValidationError
from import_export.forms import ConfirmImportForm

from core.admin_import_formats import SUPPORTED_FILE_TYPES, detect_import_file_type


PLACEHOLDER_PATTERN = re.compile(r'\{\{([^{}]+)\}\}')
MAX_IMPORT_FILE_BYTES = 5 * 1024 * 1024


def validate_import_mapping(mapping, allowed_fields: set[str] | None = None):
    if not isinstance(mapping, dict):
        raise ValidationError('Mapiranje mora biti JSON objekt.')
    file_settings = mapping.get('file')
    field_mapping = mapping.get('fields')
    if not isinstance(file_settings, dict) or not isinstance(field_mapping, dict):
        raise ValidationError("Mapiranje mora sadržavati objekte 'file' i 'fields'.")
    file_type = str(file_settings.get('type', '')).upper()
    if file_type not in SUPPORTED_FILE_TYPES:
        raise ValidationError('Nepodržan tip datoteke.')
    encoding = file_settings.get('encoding', 'cp1250')
    try:
        codecs.lookup(encoding)
    except (LookupError, TypeError) as exc:
        raise ValidationError('Nepoznat encoding datoteke.') from exc
    separator = file_settings.get('column_separator', ';')
    if not isinstance(separator, str) or len(separator) != 1:
        raise ValidationError('Separator stupaca mora biti jedan znak.')
    try:
        header = int(file_settings.get('header', 0))
    except (TypeError, ValueError) as exc:
        raise ValidationError('Redak zaglavlja mora biti cijeli broj.') from exc
    if header < 0:
        raise ValidationError('Redak zaglavlja ne može biti negativan.')
    normalized = {}
    for target, configuration in field_mapping.items():
        target = str(target)
        if isinstance(configuration, str):
            source = configuration.strip()
            if not source:
                continue
            expression = source if PLACEHOLDER_PATTERN.search(source) else f'{{{{{source}}}}}'
            configuration = {'expression': expression}
        if not isinstance(configuration, dict):
            raise ValidationError(f"Mapiranje polja '{target}' nije ispravno.")
        expression = configuration.get('expression', '')
        if not isinstance(expression, str) or not expression.strip():
            continue
        normalized_configuration = {'expression': expression.strip()}
        lookup_field = configuration.get('lookup_field')
        if lookup_field:
            if not isinstance(lookup_field, str):
                raise ValidationError(f"Način prepoznavanja polja '{target}' nije ispravan.")
            normalized_configuration['lookup_field'] = lookup_field
        normalized[target] = normalized_configuration
    if not normalized:
        raise ValidationError('Mapirajte barem jedno polje modela.')
    if allowed_fields is not None:
        unknown = set(normalized) - allowed_fields
        if unknown:
            raise ValidationError('Nepoznata ciljna polja: ' + ', '.join(sorted(unknown)))
    mapping['fields'] = normalized
    mapping['file']['type'] = file_type
    mapping['file']['header'] = header
    mapping['file']['batch_size'] = 1000
    return mapping


class ModelMappingImportForm(forms.Form):
    import_file = forms.FileField(
        label='Datoteka',
        widget=forms.ClearableFileInput(attrs={
            'accept': '.csv,.xls,.xlsx,.json,.xml',
            'class': 'guess_format',
        }),
    )
    file_type = forms.CharField(widget=forms.HiddenInput(), required=False)
    encoding = forms.ChoiceField(
        label='Encoding',
        choices=(
            ('cp1250', 'Windows-1250'),
            ('utf-8', 'UTF-8'),
            ('utf-8-sig', 'UTF-8 s BOM-om'),
            ('iso-8859-2', 'ISO-8859-2'),
        ),
        initial='cp1250',
    )
    column_separator = forms.CharField(
        label='Separator stupaca', initial=';', max_length=1, required=False,
    )
    header = forms.IntegerField(
        label='Redak zaglavlja',
        help_text='Indeks počinje od 0; 0 označava prvi redak.',
        initial=0,
        min_value=0,
    )
    root = forms.CharField(
        label='Root podataka', widget=forms.Select(choices=()), required=False, initial='$',
    )
    resource = forms.CharField(widget=forms.HiddenInput(), required=False, initial='0')
    source_columns = forms.CharField(widget=forms.HiddenInput(), required=False, initial='[]')
    source_samples = forms.CharField(widget=forms.HiddenInput(), required=False, initial='[]')
    mapping = forms.JSONField(widget=forms.HiddenInput())

    class Media:
        js = ('import_export/guess_format.js',)

    def __init__(self, *args, allowed_fields=None, **kwargs):
        self.allowed_fields = set(allowed_fields or ())
        super().__init__(*args, **kwargs)

    def clean_import_file(self):
        uploaded_file = self.cleaned_data['import_file']
        if uploaded_file.size > MAX_IMPORT_FILE_BYTES:
            raise ValidationError('Datoteka smije imati najviše 5 MB.')
        self.detected_file_type = detect_import_file_type(uploaded_file.name)
        return uploaded_file

    def clean(self):
        cleaned = super().clean()
        uploaded_file = cleaned.get('import_file')
        if uploaded_file:
            cleaned['file_type'] = self.detected_file_type
        mapping = cleaned.get('mapping')
        if mapping is not None:
            try:
                cleaned['mapping'] = validate_import_mapping(mapping, self.allowed_fields)
            except ValidationError as exc:
                self.add_error('mapping', exc)
        return cleaned


class ModelMappingConfirmImportForm(ConfirmImportForm):
    mapping = forms.JSONField(widget=forms.HiddenInput())

    def __init__(self, *args, allowed_fields=None, **kwargs):
        self.allowed_fields = set(allowed_fields or ())
        super().__init__(*args, **kwargs)

    def clean_mapping(self):
        return validate_import_mapping(self.cleaned_data['mapping'], self.allowed_fields)
