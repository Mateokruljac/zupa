from django.apps import apps
from django.contrib import admin
from django_tenants.admin import TenantAdminMixin

from django_multitenant.models import Domain, Tenant, User
from core.admin_imports import enable_app_model_import_export


class DomainInline(admin.TabularInline):
    model = Domain
    extra = 1


@admin.register(Tenant)
class TenantAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'schema_name', 'created_on')
    search_fields = ('name', 'schema_name')
    inlines = (DomainInline,)


@admin.register(Domain)
class DomainAdmin(admin.ModelAdmin):
    list_display = ('domain', 'tenant', 'is_primary')
    list_filter = ('is_primary',)
    search_fields = ('domain',)


enable_app_model_import_export(
    *apps.get_app_config('django_multitenant').get_models(),
    excluded=(User,),
)
