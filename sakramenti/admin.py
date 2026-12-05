"""Django admin registracije za Sakramenti."""
from django.apps import apps
from django.contrib import admin

from core.admin_imports import enable_app_model_import_export
from core.admin_filters import DateRangeFieldListFilter
from sakramenti.models import (
    BaptismDetailsHistory,
    FuneralDetailsHistory,
    MarriageDetailsHistory,
)


class ReadOnlySacramentalHistoryAdmin(admin.ModelAdmin):
    """Pretraživ, ali nepromjenjiv prikaz snapshot povijesti."""

    read_only_history = True
    list_display = (
        'created_at', 'event', 'change_type', 'changed_by', 'content_hash',
    )
    list_filter = (
        'change_type',
        ('created_at', DateRangeFieldListFilter),
    )
    search_fields = (
        'event__public_identifier', 'content_hash', 'changed_by__email',
    )
    autocomplete_fields = ('event', 'changed_by')
    ordering = ('-created_at', '-id')


@admin.register(BaptismDetailsHistory)
class BaptismDetailsHistoryAdmin(ReadOnlySacramentalHistoryAdmin):
    autocomplete_fields = ('baptism_details', 'event', 'changed_by')


@admin.register(MarriageDetailsHistory)
class MarriageDetailsHistoryAdmin(ReadOnlySacramentalHistoryAdmin):
    autocomplete_fields = ('marriage_details', 'event', 'changed_by')


@admin.register(FuneralDetailsHistory)
class FuneralDetailsHistoryAdmin(ReadOnlySacramentalHistoryAdmin):
    autocomplete_fields = ('funeral_details', 'event', 'changed_by')


enable_app_model_import_export(*apps.get_app_config('sakramenti').get_models())
