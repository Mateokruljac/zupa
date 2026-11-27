"""Django admin registracije za Financije."""
from django.apps import apps
from django.contrib import admin

from core.admin_imports import enable_app_model_import_export


enable_app_model_import_export(*apps.get_app_config('financije').get_models())
