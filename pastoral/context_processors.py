import re

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone
from django_tenants.utils import get_public_schema_name

from pastoral.models import Parish, ParishMembership
from pastoral.services.data import ParishDataService
from pastoral.services.tenant_settings import TenantSettingsService
from pastoral.services.admin_interface_theme import (
    synchronize_admin_interface_theme,
)
from django_multitenant.schema import with_tenant_schema
from pastoral.services.permissions import (
    current_nav_page,
    filter_nav,
    group_nav_sections,
    sidebar_visibility_from_settings,
)


def current_platform_color() -> dict:
    from django.db.utils import ProgrammingError

    try:
        return TenantSettingsService.load_appearance()
    except ProgrammingError:
        from core.models import Settings

        return Settings.default_platform_color()


THEME_COLOR_PATTERN = re.compile(r'^#[0-9a-fA-F]{6}$')
PUBLIC_ADMIN_THEME = {
    'primary_color': '#4A3D6B',
    'accent_color': '#9A8FB8',
}


def _is_public_schema() -> bool:
    return getattr(connection, 'schema_name', None) == get_public_schema_name()


def _public_control_plane_context() -> dict:
    """Public admin must never query tables which exist only in tenant schemas."""
    from core.models import Settings

    platform_color = Settings.default_platform_color()
    return {
        'technical_admin_theme': PUBLIC_ADMIN_THEME,
        'platform_color': platform_color,
        'parish_settings': platform_color,
        'nav_items': [],
        'nav_sections': [],
    }


def _valid_theme_color(color_value, fallback_color):
    normalized_color = str(color_value or '').strip()
    if THEME_COLOR_PATTERN.fullmatch(normalized_color):
        return normalized_color
    return fallback_color


@with_tenant_schema
def _technical_admin_theme(request):
    from pastoral.models import Parish

    selected_parish = None
    if request.user.is_authenticated:
        current_date_time = timezone.now()
        active_memberships = list(
            ParishMembership.objects
            .select_related('parish')
            .filter(
                user=request.user,
                status=ParishMembership.Status.ACTIVE,
                valid_from__lte=current_date_time,
            )
            .filter(
                Q(valid_until__isnull=True)
                | Q(valid_until__gte=current_date_time)
            )[:2]
        )
        if len(active_memberships) == 1:
            selected_parish = active_memberships[0].parish

    if selected_parish is None:
        selected_parish = (
            Parish.objects
            .filter(slug=settings.PARISH_DEFAULT_SLUG)
            .first()
        )

    parish_settings = (
        TenantSettingsService(selected_parish).load()
        if selected_parish
        else current_platform_color()
    )
    legacy_theme = parish_settings.get('theme') or {}
    technical_admin_theme = {
        'primary_color': _valid_theme_color(
            parish_settings.get('primaryColor') or legacy_theme.get('primary'),
            '#5c2e3a',
        ),
        'accent_color': _valid_theme_color(
            parish_settings.get('accentColor') or legacy_theme.get('accent'),
            '#b8922a',
        ),
    }
    synchronize_admin_interface_theme(
        technical_admin_theme['primary_color'],
        technical_admin_theme['accent_color'],
    )
    return technical_admin_theme


def pastoral_globals(request):
    if _is_public_schema():
        return _public_control_plane_context()

    platform_color = current_platform_color()
    is_technical_admin = (
        request.resolver_match
        and request.resolver_match.namespace == 'admin'
    )
    if is_technical_admin:
        return {
            'technical_admin_theme': _technical_admin_theme(request),
            'platform_color': platform_color,
        }
    if not request.user.is_authenticated:
        return {
            'platform_color': platform_color,
            'parish_settings': platform_color,
        }
    parish_data_service = ParishDataService.for_request(request)
    current_page = current_nav_page(request)
    parish_settings = parish_data_service.load_settings()
    parish_data = getattr(request, '_pastoral_parish_data', None)
    if parish_data is None:
        parish_data = parish_data_service.load()
    tenant_context = getattr(request, 'tenant_context', None)
    active_role = tenant_context.role if tenant_context else request.user.role
    navigation_items = filter_nav(
        active_role,
        current_page,
        sidebar_visibility_from_settings(parish_settings),
    )
    return {
        'platform_color': platform_color,
        'parish_settings': parish_settings,
        'nav_items': navigation_items,
        'nav_sections': group_nav_sections(navigation_items),
        'current_page': current_page,
        'active_role_label': dict(ParishMembership.Role.choices).get(
            active_role,
            request.user.role_label,
        ),
    }
