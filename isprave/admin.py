"""Django admin registracije za Isprave."""
from django.apps import apps
from django.contrib import admin

from core.admin_imports import enable_app_model_import_export
from core.admin_filters import DateRangeFieldListFilter
from isprave.models import (
    RegisterTemplate,
    RegisterTemplateVersion,
    RegistryAuditEvent,
)
from pastoral.admin_mixins import (
    ProtectedReferenceAdminMixin,
    tenant_admin_request_allowed,
)


@admin.register(RegisterTemplate)
class RegisterTemplateAdmin(ProtectedReferenceAdminMixin, admin.ModelAdmin):
    list_display = (
        'name', 'event_type', 'owner_scope', 'canonical_tradition',
        'is_official', 'is_active',
    )
    list_filter = (
        'event_type', 'owner_scope', 'canonical_tradition',
        'is_official', 'is_active',
    )
    search_fields = ('name', 'code')
    autocomplete_fields = ('ecclesiastical_jurisdiction',)
    readonly_fields = ('id',)

    def save_model(self, request, register_template, form, change):
        register_template.full_clean()
        super().save_model(request, register_template, form, change)


@admin.register(RegisterTemplateVersion)
class RegisterTemplateVersionAdmin(ProtectedReferenceAdminMixin, admin.ModelAdmin):
    list_display = ('template', 'version_number', 'status', 'effective_from', 'published_at')
    list_filter = (
        'status', 'template__event_type',
        ('effective_from', DateRangeFieldListFilter),
        ('published_at', DateRangeFieldListFilter),
    )
    search_fields = ('template__name', 'template__code')
    autocomplete_fields = ('template', 'published_by')
    readonly_fields = ('id', 'created_at', 'updated_at')

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj and obj.status in {
            RegisterTemplateVersion.Status.PUBLISHED,
            RegisterTemplateVersion.Status.RETIRED,
        }:
            readonly.extend((
                'template', 'version_number', 'field_schema',
                'validation_schema', 'terminology', 'print_configuration',
                'effective_from', 'published_by', 'published_at',
            ))
        return tuple(dict.fromkeys(readonly))

    def save_model(self, request, template_version, form, change):
        template_version.full_clean()
        super().save_model(request, template_version, form, change)


@admin.register(RegistryAuditEvent)
class RegistryAuditEventAdmin(ProtectedReferenceAdminMixin, admin.ModelAdmin):
    read_only_history = True
    list_display = ('occurred_at', 'event_type', 'target_type', 'target_id', 'outcome', 'actor')
    list_filter = (
        'outcome', 'event_type',
        ('occurred_at', DateRangeFieldListFilter),
    )
    search_fields = ('target_id', 'actor__email')
    readonly_fields = tuple(field.name for field in RegistryAuditEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)


enable_app_model_import_export(*apps.get_app_config('isprave').get_models())
