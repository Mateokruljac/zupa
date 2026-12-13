from django.apps import apps
from django.contrib import admin

from core.models import (
    BackgroundTaskFailure,
    ScheduleReservation,
    SchedulingResource,
    Settings,
    WorkflowAuditEvent,
)
from pastoral.admin_mixins import (
    ParishTechnicalAdminMixin,
    tenant_admin_request_allowed,
)
from core.admin_imports import enable_app_model_import_export
from core.admin_filters import DateRangeFieldListFilter


@admin.register(Settings)
class SettingsAdmin(ParishTechnicalAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'updated_at')
    search_fields = ('name', 'description')
    readonly_fields = ('id', 'unified_key', 'created_at', 'updated_at')
    fields = (
        'name',
        'value',
        'description',
        'is_active',
        'id',
        'unified_key',
        'created_at',
        'updated_at',
    )


@admin.register(WorkflowAuditEvent)
class WorkflowAuditEventAdmin(ParishTechnicalAdminMixin, admin.ModelAdmin):
    read_only_history = True
    list_display = (
        'created_at', 'model_label', 'target_id', 'action',
        'source_status', 'target_status', 'actor',
    )
    list_filter = (
        'model_label', 'action', 'source_status', 'target_status',
        ('created_at', DateRangeFieldListFilter),
    )
    search_fields = ('target_id', 'actor__email')
    readonly_fields = tuple(
        field.name for field in WorkflowAuditEvent._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BackgroundTaskFailure)
class BackgroundTaskFailureAdmin(ParishTechnicalAdminMixin, admin.ModelAdmin):
    list_display = (
        'created_at', 'task_name', 'exception_type', 'attempt_count',
        'is_resolved', 'resolved_at',
    )
    list_filter = (
        'is_resolved', 'task_name', 'exception_type',
        ('created_at', DateRangeFieldListFilter),
    )
    search_fields = ('task_id', 'task_name', 'error_message')
    list_select_related = ('resolved_by',)
    list_per_page = 30
    readonly_fields = (
        'id', 'task_id', 'task_name', 'tenant_schema', 'exception_type',
        'error_message', 'safe_context', 'attempt_count', 'created_at',
        'updated_at', 'resolved_at', 'resolved_by',
    )
    fields = (
        'created_at', 'task_name', 'task_id', 'tenant_schema',
        'exception_type', 'error_message', 'safe_context', 'attempt_count',
        'is_resolved', 'resolution_note', 'resolved_at', 'resolved_by',
        'updated_at', 'id',
    )
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, failure, form, change):
        from django.utils import timezone

        if failure.is_resolved:
            failure.resolved_at = failure.resolved_at or timezone.now()
            failure.resolved_by = failure.resolved_by or request.user
        else:
            failure.resolved_at = None
            failure.resolved_by = None
        super().save_model(request, failure, form, change)


class ReadonlySchedulingAdmin(ParishTechnicalAdminMixin, admin.ModelAdmin):
    """Pregled izvedenog indeksa bez zaobilaženja domenskih provjera."""

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SchedulingResource)
class SchedulingResourceAdmin(ReadonlySchedulingAdmin):
    list_display = ('resource_type', 'label', 'normalized_key', 'is_active')
    list_filter = ('resource_type', 'is_active')
    search_fields = ('label', 'normalized_key')


@admin.register(ScheduleReservation)
class ScheduleReservationAdmin(ReadonlySchedulingAdmin):
    list_display = (
        'starts_at', 'ends_at', 'resource', 'conflict_level',
        'source_model', 'source_id', 'override_confirmed_by',
    )
    list_filter = (
        'conflict_level', 'source_model', 'resource__resource_type',
        ('starts_at', DateRangeFieldListFilter),
    )
    search_fields = ('title', 'source_id', 'resource__label')


enable_app_model_import_export(*apps.get_app_config('core').get_models())
