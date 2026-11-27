"""Django admin registracije za Župni ured."""
from django.apps import apps
from django.contrib import admin

from core.admin_imports import enable_app_model_import_export
from ured.models import ParishCalendarEvent


enable_app_model_import_export(
    *apps.get_app_config('ured').get_models(),
    excluded=(ParishCalendarEvent,),
)
