"""Jedinstveni, tipizirani ulaz za postavke župe i izgleda tenanta."""
from __future__ import annotations

import copy
import math
import re
from typing import TypedDict

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction

from core.models import Settings
from django_multitenant.schema import with_tenant_schema
from pastoral.models import Parish


class TenantSettingsPayload(TypedDict, total=False):
    name: str
    shortName: str
    city: str
    diocese: str
    pastor: str
    phone: str
    email: str
    logoUrl: str
    primaryColor: str
    accentColor: str
    bgColor: str
    bgPatternColor: str
    themePresetId: str
    customTheme: bool
    colorScheme: str
    defaultMassIntentionStipend: float
    luknoDefaultAmount: float


DEFAULT_TENANT_SETTINGS: TenantSettingsPayload = {
    'name': 'Župa Blažene Djevice Marije',
    'shortName': 'Bl. Djevice Marije',
    'city': 'Slavonski Brod',
    'diocese': 'Đakovačko-osječka nadbiskupija',
    'pastor': 'vlč. Krunoslav Karas',
    'phone': '+385 35 000 000',
    'email': 'ured@zupa-bdm-sb.hr',
    'logoUrl': '',
    'defaultMassIntentionStipend': 0,
    'luknoDefaultAmount': 0,
}

IDENTITY_SETTING_KEYS = frozenset({
    'name',
    'shortName',
    'city',
    'diocese',
    'pastor',
    'phone',
    'email',
    'logoUrl',
})
OPERATIONAL_SETTING_KEYS = frozenset({
    'defaultMassIntentionStipend',
    'luknoDefaultAmount',
})
APPEARANCE_SETTING_KEYS = frozenset(Settings.THEME_SETTING_KEYS)
SUPPORTED_SETTING_KEYS = (
    IDENTITY_SETTING_KEYS
    | OPERATIONAL_SETTING_KEYS
    | APPEARANCE_SETTING_KEYS
)

_REQUIRED_TEXT_KEYS = frozenset({'name', 'city', 'diocese', 'pastor'})
_TEXT_MAX_LENGTHS = {
    'name': 200,
    'shortName': 100,
    'city': 100,
    'diocese': 200,
    'pastor': 100,
    'phone': 30,
}
_COLOR_KEYS = frozenset({
    'primaryColor',
    'accentColor',
    'bgColor',
    'bgPatternColor',
})
_COLOR_PATTERN = re.compile(r'^#[0-9a-fA-F]{6}$')
_PRESET_PATTERN = re.compile(r'^[a-z0-9-]{1,40}$')
_HTTP_URL_VALIDATOR = URLValidator(schemes=('http', 'https'))


def parse_operational_amount(value) -> float:
    """Nenegativan iznos iz postavki (stipend, zadani lukno)."""
    if isinstance(value, bool):
        raise ValidationError('Iznos mora biti broj.')
    try:
        amount = float(value)
    except (TypeError, ValueError):
        raise ValidationError('Iznos mora biti broj.') from None
    if not math.isfinite(amount) or amount < 0:
        raise ValidationError('Iznos mora biti nenegativan konačan broj.')
    return amount


def _validated_updates(payload: dict) -> dict:
    """Validira podržani podskup bez prihvaćanja budućih tajnih postavki."""
    normalized = {}
    errors = {}

    for key in IDENTITY_SETTING_KEYS:
        if key not in payload:
            continue
        value = payload[key]
        if value is None:
            value = ''
        if not isinstance(value, str):
            errors[key] = 'Vrijednost mora biti tekst.'
            continue
        value = value.strip()
        if key in _REQUIRED_TEXT_KEYS and not value:
            errors[key] = 'Vrijednost je obvezna.'
            continue
        maximum = _TEXT_MAX_LENGTHS.get(key)
        if maximum and len(value) > maximum:
            errors[key] = f'Vrijednost smije imati najviše {maximum} znakova.'
            continue
        if key == 'email' and value:
            try:
                validate_email(value)
            except ValidationError:
                errors[key] = 'Unesite ispravnu e-mail adresu.'
                continue
        if key == 'logoUrl' and value:
            try:
                _HTTP_URL_VALIDATOR(value)
            except ValidationError:
                errors[key] = 'Logotip mora imati valjanu HTTP ili HTTPS adresu.'
                continue
        normalized[key] = value

    for key in _COLOR_KEYS:
        if key not in payload:
            continue
        value = str(payload[key] or '').strip().lower()
        if not _COLOR_PATTERN.fullmatch(value):
            errors[key] = 'Boja mora biti zapisana kao #RRGGBB.'
            continue
        normalized[key] = value

    if 'colorScheme' in payload:
        value = payload['colorScheme']
        if value not in {'light', 'dark'}:
            errors['colorScheme'] = 'Dopuštene vrijednosti su light i dark.'
        else:
            normalized['colorScheme'] = value

    if 'themePresetId' in payload:
        value = str(payload['themePresetId'] or '').strip()
        if not _PRESET_PATTERN.fullmatch(value):
            errors['themePresetId'] = 'Oznaka teme nije valjana.'
        else:
            normalized['themePresetId'] = value

    if 'customTheme' in payload:
        value = payload['customTheme']
        if not isinstance(value, bool):
            errors['customTheme'] = 'Vrijednost mora biti true ili false.'
        else:
            normalized['customTheme'] = value

    for amount_key in OPERATIONAL_SETTING_KEYS:
        if amount_key not in payload:
            continue
        try:
            normalized[amount_key] = parse_operational_amount(payload[amount_key])
        except ValidationError as error:
            errors[amount_key] = error.messages[0]

    if errors:
        raise ValidationError(errors)
    return normalized


class TenantSettingsService:
    """Čita i sprema javne postavke tenanta kroz jedan poslovni servis."""

    def __init__(self, parish: Parish):
        self.parish = parish

    @staticmethod
    @with_tenant_schema
    def load_appearance() -> dict:
        return Settings.load_platform_color()

    @with_tenant_schema
    def load(self) -> dict:
        merged = copy.deepcopy(DEFAULT_TENANT_SETTINGS)
        stored_settings = copy.deepcopy(self.parish.settings or {})
        for theme_key in APPEARANCE_SETTING_KEYS:
            stored_settings.pop(theme_key, None)
        merged.update(stored_settings)
        jurisdiction_name = self.parish.diocese_display_name()
        if jurisdiction_name:
            merged['diocese'] = jurisdiction_name
        merged['_parishId'] = self.parish.slug
        merged.update(self.load_appearance())
        return merged

    @with_tenant_schema
    def save(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValidationError('Postavke moraju biti objekt.')
        updates = _validated_updates(payload)

        with transaction.atomic():
            locked_parish = Parish.objects.select_for_update().get(
                pk=self.parish.pk,
            )
            stored_settings = copy.deepcopy(locked_parish.settings or {})
            for theme_key in APPEARANCE_SETTING_KEYS:
                stored_settings.pop(theme_key, None)
            for key in IDENTITY_SETTING_KEYS | OPERATIONAL_SETTING_KEYS:
                if key in updates:
                    stored_settings[key] = updates[key]
            stored_settings['_parishId'] = locked_parish.slug

            appearance_updates = {
                key: updates[key]
                for key in APPEARANCE_SETTING_KEYS
                if key in updates
            }
            if appearance_updates:
                appearance = Settings.save_platform_color(appearance_updates)
                from pastoral.services.admin_interface_theme import (
                    synchronize_admin_interface_theme,
                )

                synchronize_admin_interface_theme(
                    appearance.get('primaryColor'),
                    appearance.get('accentColor'),
                )

            locked_parish.settings = stored_settings
            locked_parish.save(update_fields=['settings', 'updated_at'])
            self.parish = locked_parish

        return self.load()

    def update_appearance(self, payload: dict) -> dict:
        unsupported_keys = set(payload) - APPEARANCE_SETTING_KEYS
        if unsupported_keys:
            raise ValidationError({
                key: 'Ova postavka nije dio izgleda tenanta.'
                for key in unsupported_keys
            })
        return self.save(payload)
