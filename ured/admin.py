"""Django admin registracije za Župni ured."""
from django.apps import apps
from django.contrib import admin

from core.admin_imports import enable_app_model_import_export
from core.admin_filters import DateRangeFieldListFilter
from ured.models import ParishCalendarEvent, PublicSubmission
from ured.services.public_submission_commands import save_public_submission


@admin.register(PublicSubmission)
class PublicSubmissionAdmin(admin.ModelAdmin):
    list_display = (
        'submitted_at', 'person_name', 'form_type', 'status',
        'notification_sent_at', 'notification_attempts', 'parish',
    )
    list_filter = (
        'status', 'form_type',
        ('created_at', DateRangeFieldListFilter),
        ('notification_sent_at', DateRangeFieldListFilter),
    )
    search_fields = (
        'public_identifier', 'person_name', 'email', 'phone',
    )
    autocomplete_fields = (
        'parish', 'converted_person', 'converted_event', 'converted_candidate',
    )
    readonly_fields = (
        'id', 'created_at', 'updated_at',
        'notification_task_id', 'notification_attempts',
        'notification_started_at', 'notification_sent_at',
    )

    def save_model(self, request, submission, form, change):
        save_public_submission(
            submission,
            actor=request.user,
            source='django_admin',
        )

    def has_delete_permission(self, request, obj=None):
        return False


enable_app_model_import_export(
    *apps.get_app_config('ured').get_models(),
    excluded=(ParishCalendarEvent,),
)
