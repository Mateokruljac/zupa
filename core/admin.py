from django.apps import apps
from django.contrib import admin

from core.models import Settings
from pastoral.admin_mixins import ParishTechnicalAdminMixin
from core.admin_imports import enable_app_model_import_export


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


enable_app_model_import_export(*apps.get_app_config('core').get_models())
