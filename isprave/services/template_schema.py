"""Verzionirani ugovor polja za matične predloške i njihove zapise."""
from __future__ import annotations

import re
from types import MethodType
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


FIELD_NAME_PATTERN = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
SUPPORTED_FIELD_TYPES = frozenset({
    'string', 'text', 'integer', 'number', 'boolean', 'date', 'datetime',
    'choice', 'multichoice', 'email',
})
FORM_FIELD_PREFIX = 'template__'


def _choice_pairs(raw_choices) -> list[tuple[object, str]]:
    if raw_choices in (None, ''):
        return []
    if not isinstance(raw_choices, list):
        raise ValidationError('Dopuštene vrijednosti moraju biti JSON lista.')
    pairs = []
    seen = set()
    for choice in raw_choices:
        if isinstance(choice, dict):
            value = choice.get('value')
            label = str(choice.get('label') or value or '')
        else:
            value = choice
            label = str(choice)
        if value is None or isinstance(value, (dict, list)):
            raise ValidationError('Svaka dopuštena vrijednost mora biti skalarna.')
        marker = (type(value).__name__, str(value))
        if marker in seen:
            raise ValidationError(f'Dopuštena vrijednost „{value}” ponavlja se.')
        seen.add(marker)
        pairs.append((value, label))
    return pairs


def normalized_field_definitions(field_schema) -> list[dict]:
    if not isinstance(field_schema, list):
        raise ValidationError({'field_schema': 'Definicije polja moraju biti JSON lista.'})
    definitions = []
    seen_codes = set()
    for index, raw_field in enumerate(field_schema):
        if not isinstance(raw_field, dict):
            raise ValidationError({
                'field_schema': f'Polje na mjestu {index + 1} mora biti JSON objekt.',
            })
        code = str(raw_field.get('code') or '').strip()
        if not FIELD_NAME_PATTERN.fullmatch(code):
            raise ValidationError({
                'field_schema': (
                    f'Kod polja „{code}” nije valjan. Koristite slova, brojke i podvlaku.'
                ),
            })
        if code in seen_codes:
            raise ValidationError({'field_schema': f'Kod polja „{code}” ponavlja se.'})
        seen_codes.add(code)
        for flag_name in ('required', 'read_only', 'readOnly'):
            if flag_name in raw_field and not isinstance(raw_field[flag_name], bool):
                raise ValidationError({
                    'field_schema': (
                        f'Pravilo {flag_name} polja „{code}” mora biti da/ne.'
                    ),
                })
        field_type = str(raw_field.get('type') or 'string').strip().lower()
        if field_type not in SUPPORTED_FIELD_TYPES:
            raise ValidationError({
                'field_schema': f'Polje „{code}” ima nepodržanu vrstu „{field_type}”.',
            })
        choice_pairs = _choice_pairs(
            raw_field.get('choices', raw_field.get('allowed_values'))
        )
        if field_type in {'choice', 'multichoice'} and not choice_pairs:
            raise ValidationError({
                'field_schema': f'Polje „{code}” mora imati dopuštene vrijednosti.',
            })
        try:
            order = int(raw_field.get('order', index))
        except (TypeError, ValueError) as error:
            raise ValidationError({
                'field_schema': f'Redoslijed polja „{code}” mora biti cijeli broj.',
            }) from error
        definitions.append({
            **raw_field,
            'code': code,
            'label': str(raw_field.get('label') or code),
            'type': field_type,
            'required': bool(raw_field.get('required', False)),
            'help_text': str(
                raw_field.get('help_text') or raw_field.get('helpText') or ''
            ),
            'order': order,
            'read_only': bool(
                raw_field.get('read_only', raw_field.get('readOnly', False))
                or raw_field.get('source')
            ),
            'choice_pairs': choice_pairs,
        })
    return sorted(definitions, key=lambda field: (field['order'], field['code']))


def validate_template_definition(template_version) -> None:
    fields = normalized_field_definitions(template_version.field_schema)
    validation_schema = template_version.validation_schema
    print_configuration = template_version.print_configuration
    if not isinstance(validation_schema, dict):
        raise ValidationError({
            'validation_schema': 'Pravila validacije moraju biti JSON objekt.',
        })
    if not isinstance(print_configuration, dict):
        raise ValidationError({
            'print_configuration': 'Postavke ispisa moraju biti JSON objekt.',
        })
    known_codes = {field['code'] for field in fields}
    required_codes = validation_schema.get('required', [])
    if not isinstance(required_codes, list):
        raise ValidationError({'validation_schema': 'Pravilo required mora biti lista.'})
    if any(not isinstance(code, str) for code in required_codes):
        raise ValidationError({
            'validation_schema': 'Svaka vrijednost u required mora biti kod polja.',
        })
    unknown_required = set(required_codes) - known_codes
    if unknown_required:
        raise ValidationError({
            'validation_schema': (
                'Obvezna polja nisu definirana: ' + ', '.join(sorted(unknown_required))
            ),
        })
    read_only_codes = {field['code'] for field in fields if field['read_only']}
    read_only_required = (
        set(required_codes)
        | {field['code'] for field in fields if field['required']}
    ) & read_only_codes
    if read_only_required:
        raise ValidationError({
            'validation_schema': (
                'Polja dobivena iz domenskog zapisa ne mogu biti custom obvezna: '
                + ', '.join(sorted(read_only_required))
            ),
        })
    if not isinstance(validation_schema.get('additionalProperties', False), bool):
        raise ValidationError({
            'validation_schema': 'Pravilo additionalProperties mora biti da/ne.',
        })
    properties = validation_schema.get('properties', {})
    if not isinstance(properties, dict):
        raise ValidationError({'validation_schema': 'Pravilo properties mora biti objekt.'})
    unknown_properties = set(properties) - known_codes
    if unknown_properties:
        raise ValidationError({
            'validation_schema': (
                'Pravila postoje za nepoznata polja: '
                + ', '.join(sorted(unknown_properties))
            ),
        })
    if any(not isinstance(rule, dict) for rule in properties.values()):
        raise ValidationError({
            'validation_schema': 'Svako pravilo polja mora biti JSON objekt.',
        })
    for code, rules in properties.items():
        if rules.get('enum') is not None and not isinstance(rules['enum'], list):
            raise ValidationError({
                'validation_schema': f'Pravilo enum za „{code}” mora biti lista.',
            })
        if rules.get('pattern'):
            try:
                re.compile(str(rules['pattern']))
            except re.error as error:
                raise ValidationError({
                    'validation_schema': f'Pravilo pattern za „{code}” nije valjano.',
                }) from error
        for rule_name in ('minLength', 'maxLength'):
            if rules.get(rule_name) is not None:
                try:
                    numeric_rule = int(rules[rule_name])
                except (TypeError, ValueError) as error:
                    raise ValidationError({
                        'validation_schema': f'Pravilo {rule_name} za „{code}” mora biti broj.',
                    }) from error
                if numeric_rule < 0:
                    raise ValidationError({
                        'validation_schema': f'Pravilo {rule_name} za „{code}” ne smije biti negativno.',
                    })
        for rule_name in ('minimum', 'maximum'):
            if rules.get(rule_name) is not None:
                try:
                    Decimal(str(rules[rule_name]))
                except (InvalidOperation, TypeError, ValueError) as error:
                    raise ValidationError({
                        'validation_schema': f'Pravilo {rule_name} za „{code}” mora biti broj.',
                    }) from error
    print_fields = (
        print_configuration.get('field_order')
        or print_configuration.get('fields')
        or []
    )
    if not isinstance(print_fields, list):
        raise ValidationError({
            'print_configuration': 'Redoslijed polja ispisa mora biti lista.',
        })
    if any(not isinstance(code, str) for code in print_fields):
        raise ValidationError({
            'print_configuration': 'Svaka vrijednost redoslijeda ispisa mora biti kod polja.',
        })
    unknown_print_fields = set(print_fields) - known_codes
    if unknown_print_fields:
        raise ValidationError({
            'print_configuration': (
                'Ispis navodi nepoznata polja: '
                + ', '.join(sorted(unknown_print_fields))
            ),
        })
    hidden_print_fields = print_configuration.get('hidden_fields', [])
    if not isinstance(hidden_print_fields, list):
        raise ValidationError({
            'print_configuration': 'Skrivena polja ispisa moraju biti lista.',
        })
    unknown_hidden_fields = set(hidden_print_fields) - known_codes
    if unknown_hidden_fields:
        raise ValidationError({
            'print_configuration': (
                'Skrivena su nepoznata polja: '
                + ', '.join(sorted(unknown_hidden_fields))
            ),
        })
    if (
        'enabled' in print_configuration
        and not isinstance(print_configuration['enabled'], bool)
    ):
        raise ValidationError({
            'print_configuration': 'Pravilo enabled mora biti da/ne.',
        })


def _is_empty(value) -> bool:
    return value is None or value == '' or value == []


def _field_error(code: str, message: str):
    raise ValidationError({code: message})


def _validate_value(field: dict, value, rules: dict) -> None:
    code = field['code']
    field_type = field['type']
    if field_type in {'string', 'text', 'choice', 'email', 'date', 'datetime'}:
        if not isinstance(value, str):
            _field_error(code, 'Vrijednost mora biti tekst.')
    elif field_type == 'integer':
        if isinstance(value, bool) or not isinstance(value, int):
            _field_error(code, 'Vrijednost mora biti cijeli broj.')
    elif field_type == 'number':
        if isinstance(value, bool):
            _field_error(code, 'Vrijednost mora biti broj.')
        try:
            Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            _field_error(code, 'Vrijednost mora biti broj.')
    elif field_type == 'boolean':
        if not isinstance(value, bool):
            _field_error(code, 'Vrijednost mora biti da/ne.')
    elif field_type == 'multichoice':
        if not isinstance(value, list):
            _field_error(code, 'Vrijednost mora biti lista odabira.')

    if field_type == 'date':
        try:
            date.fromisoformat(value)
        except ValueError:
            _field_error(code, 'Unesite ispravan datum.')
    elif field_type == 'datetime':
        try:
            datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            _field_error(code, 'Unesite ispravan datum i vrijeme.')
    elif field_type == 'email':
        try:
            validate_email(value)
        except ValidationError:
            _field_error(code, 'Unesite ispravnu adresu e-pošte.')

    allowed = [choice[0] for choice in field['choice_pairs']]
    rule_enum = rules.get('enum')
    if rule_enum is not None:
        if not isinstance(rule_enum, list):
            _field_error(code, 'Pravilo enum mora biti lista.')
        allowed = rule_enum
    if allowed:
        selected = value if field_type == 'multichoice' else [value]
        if any(item not in allowed for item in selected):
            _field_error(code, 'Odabrana vrijednost nije dopuštena.')

    if isinstance(value, str):
        minimum_length = rules.get('minLength')
        maximum_length = rules.get('maxLength')
        if minimum_length is not None and len(value) < int(minimum_length):
            _field_error(code, f'Vrijednost mora imati barem {minimum_length} znakova.')
        if maximum_length is not None and len(value) > int(maximum_length):
            _field_error(code, f'Vrijednost smije imati najviše {maximum_length} znakova.')
        pattern = rules.get('pattern')
        if pattern:
            try:
                matches = re.search(str(pattern), value)
            except re.error:
                _field_error(code, 'Pravilo uzorka nije valjani regularni izraz.')
            if not matches:
                _field_error(code, 'Vrijednost ne odgovara propisanom obliku.')

    if field_type in {'integer', 'number'}:
        numeric_value = Decimal(str(value))
        if rules.get('minimum') is not None and numeric_value < Decimal(str(rules['minimum'])):
            _field_error(code, f'Vrijednost mora biti barem {rules["minimum"]}.')
        if rules.get('maximum') is not None and numeric_value > Decimal(str(rules['maximum'])):
            _field_error(code, f'Vrijednost smije biti najviše {rules["maximum"]}.')


def validate_custom_values(template_version, custom_values) -> None:
    if template_version is None:
        if custom_values:
            raise ValidationError({
                'custom_values': 'Dodatna polja zahtijevaju verziju predloška.',
            })
        return
    validate_template_definition(template_version)
    if not isinstance(custom_values, dict):
        raise ValidationError({'custom_values': 'Dodatna polja moraju biti JSON objekt.'})
    fields = normalized_field_definitions(template_version.field_schema)
    editable_fields = {
        field['code']: field for field in fields if not field['read_only']
    }
    validation_schema = template_version.validation_schema or {}
    unknown_codes = set(custom_values) - set(editable_fields)
    if unknown_codes and not validation_schema.get('additionalProperties', False):
        raise ValidationError({
            'custom_values': (
                'Nepoznata polja za ovu verziju: ' + ', '.join(sorted(unknown_codes))
            ),
        })
    required_codes = {
        field['code'] for field in editable_fields.values() if field['required']
    } | set(validation_schema.get('required') or [])
    missing = [
        code for code in sorted(required_codes)
        if code in editable_fields and _is_empty(custom_values.get(code))
    ]
    if missing:
        raise ValidationError({
            code: 'Polje je obvezno prema objavljenoj verziji predloška.'
            for code in missing
        })
    rules_by_code = validation_schema.get('properties') or {}
    for code, value in custom_values.items():
        field = editable_fields.get(code)
        if field is None or _is_empty(value):
            continue
        _validate_value(field, value, rules_by_code.get(code, {}))


def validate_model_custom_values(template_version, custom_values) -> None:
    """ModelForm poznaje samo JSON polje, pa detalje veže uz njega."""
    try:
        validate_custom_values(template_version, custom_values)
    except ValidationError as error:
        raise ValidationError({'custom_values': error.messages}) from error


def editable_field_definitions(template_version) -> list[dict]:
    if template_version is None:
        return []
    validate_template_definition(template_version)
    return [
        field for field in normalized_field_definitions(template_version.field_schema)
        if not field['read_only']
    ]


def _django_form_field(field: dict):
    common = {
        'label': field['label'],
        'required': field['required'],
        'help_text': field['help_text'],
    }
    field_type = field['type']
    choices = field['choice_pairs']
    if field_type == 'text':
        return forms.CharField(widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}), **common)
    if field_type in {'string', 'email'}:
        form_class = forms.EmailField if field_type == 'email' else forms.CharField
        return form_class(widget=forms.TextInput(attrs={'class': 'form-control'}), **common)
    if field_type == 'integer':
        return forms.IntegerField(widget=forms.NumberInput(attrs={'class': 'form-control'}), **common)
    if field_type == 'number':
        return forms.DecimalField(widget=forms.NumberInput(attrs={'class': 'form-control'}), **common)
    if field_type == 'boolean':
        return forms.BooleanField(**common)
    if field_type == 'date':
        return forms.DateField(widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}), **common)
    if field_type == 'datetime':
        return forms.DateTimeField(widget=forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'form-control'}), **common)
    if field_type == 'choice':
        rendered_choices = choices if field['required'] else [('', '—'), *choices]
        value_by_text = {str(value): value for value, _label in choices}
        return forms.TypedChoiceField(
            choices=rendered_choices,
            coerce=lambda value: value_by_text.get(str(value), value),
            empty_value='',
            widget=forms.Select(attrs={'class': 'form-control'}),
            **common,
        )
    if field_type == 'multichoice':
        value_by_text = {str(value): value for value, _label in choices}
        return forms.TypedMultipleChoiceField(
            choices=choices,
            coerce=lambda value: value_by_text.get(str(value), value),
            widget=forms.SelectMultiple(attrs={'class': 'form-control'}),
            **common,
        )
    raise AssertionError(f'Unsupported field type: {field_type}')


def _json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def attach_template_fields(form, template_version, *, initial_values=None):
    """Dodaj objavljena, uređiva polja postojećem Django obrascu."""
    form.template_version = template_version
    form.schema_field_names = []
    form.schema_fields = []
    if template_version is None or template_version.status not in {'published', 'retired'}:
        return form
    initial_values = dict(initial_values or {})
    for definition in editable_field_definitions(template_version):
        form_field_name = f'{FORM_FIELD_PREFIX}{definition["code"]}'
        form.fields[form_field_name] = _django_form_field(definition)
        form.fields[form_field_name].initial = initial_values.get(definition['code'])
        form.schema_field_names.append(form_field_name)
    form.schema_fields = [form[field_name] for field_name in form.schema_field_names]
    original_clean = form.clean

    def schema_clean(bound_form):
        cleaned_data = original_clean()
        values = _values_from_cleaned_data(bound_form, cleaned_data)
        try:
            validate_custom_values(template_version, values)
        except ValidationError as error:
            if hasattr(error, 'error_dict'):
                for code, field_errors in error.error_dict.items():
                    target = f'{FORM_FIELD_PREFIX}{code}'
                    target = target if target in bound_form.fields else None
                    for field_error in field_errors:
                        bound_form.add_error(target, field_error)
            else:
                bound_form.add_error(None, error)
        return cleaned_data

    form.clean = MethodType(schema_clean, form)
    return form


def _values_from_cleaned_data(form, cleaned_data) -> dict:
    values = {}
    for form_field_name in getattr(form, 'schema_field_names', []):
        code = form_field_name.removeprefix(FORM_FIELD_PREFIX)
        value = cleaned_data.get(form_field_name)
        if not _is_empty(value):
            values[code] = _json_value(value)
    return values


def extract_custom_values(form) -> dict:
    values = _values_from_cleaned_data(form, form.cleaned_data)
    validate_custom_values(getattr(form, 'template_version', None), values)
    return values


def template_form_definition(template_version) -> dict:
    """Stabilan schema payload za buduće klijente i kompatibilno čitanje."""
    validate_template_definition(template_version)
    return {
        'templateVersionId': str(template_version.pk),
        'versionNumber': template_version.version_number,
        'status': template_version.status,
        'fields': [
            {
                'code': field['code'],
                'label': field['label'],
                'type': field['type'],
                'required': field['required'],
                'helpText': field['help_text'],
                'order': field['order'],
                'readOnly': field['read_only'],
                'choices': [
                    {'value': value, 'label': label}
                    for value, label in field['choice_pairs']
                ],
            }
            for field in normalized_field_definitions(template_version.field_schema)
        ],
        'printConfiguration': dict(template_version.print_configuration or {}),
    }


def template_version_for_register_book(parish, public_identifier):
    from isprave.models import RegisterBook

    register_book = RegisterBook.objects.select_related('template_version').filter(
        parish=parish,
        public_identifier=str(public_identifier or ''),
    ).first()
    return register_book.template_version if register_book else None


def template_version_by_id(identifier):
    from isprave.models import RegisterTemplateVersion

    try:
        version_id = uuid.UUID(str(identifier))
    except (TypeError, ValueError, AttributeError):
        return None
    return RegisterTemplateVersion.objects.filter(pk=version_id).first()
