from django.apps import apps
from django.contrib import admin
from django.utils.html import format_html
from django_tenants.admin import TenantAdminMixin

from django_multitenant.admin_sites import control_plane_admin_site
from django_multitenant.models import Domain, Tenant, User
from core.admin_filters import DateRangeFieldListFilter
from core.admin_imports import enable_app_model_import_export


class DomainInline(admin.TabularInline):
    model = Domain
    extra = 1


@admin.register(Tenant, site=control_plane_admin_site)
class TenantAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = (
        'name',
        'schema_name',
        'primary_domain_link',
        'subscription_plan',
        'subscription_state',
        'subscription_valid_until',
        'days_remaining',
        'created_on',
    )
    list_filter = (
        'subscription_status',
        'subscription_plan',
        ('subscription_valid_until', DateRangeFieldListFilter),
        ('created_on', DateRangeFieldListFilter),
    )
    search_fields = ('name', 'schema_name')
    inlines = (DomainInline,)
    fieldsets = (
        ('Tenant', {'fields': ('name', 'schema_name')}),
        ('Pretplata', {
            'fields': (
                'subscription_plan',
                'subscription_status',
                'subscription_started_on',
                'subscription_valid_until',
                'subscription_notes',
            ),
        }),
        ('Tehnički podaci', {'fields': ('created_on',)}),
    )
    readonly_fields = ('created_on',)

    @admin.display(description='Primarna domena')
    def primary_domain_link(self, tenant):
        domain = tenant.domains.filter(is_primary=True).first()
        if domain is None:
            return '—'
        return format_html(
            '<a href="//{}" target="_blank" rel="noopener">{}</a>',
            domain.domain,
            domain.domain,
        )

    @admin.display(description='Stanje pretplate', ordering='subscription_status')
    def subscription_state(self, tenant):
        if tenant.subscription_is_expired:
            return 'Istekla'
        return tenant.get_subscription_status_display()

    @admin.display(description='Preostalo dana', ordering='subscription_valid_until')
    def days_remaining(self, tenant):
        remaining = tenant.subscription_days_remaining
        return '—' if remaining is None else remaining


@admin.register(Domain, site=control_plane_admin_site)
class DomainAdmin(admin.ModelAdmin):
    list_display = ('domain', 'tenant', 'is_primary')
    list_filter = ('is_primary',)
    search_fields = ('domain',)
    autocomplete_fields = ('tenant',)


enable_app_model_import_export(
    *apps.get_app_config('django_multitenant').get_models(),
    excluded=(User,),
    admin_site=control_plane_admin_site,
)
