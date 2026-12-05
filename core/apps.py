from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = 'Jezgra'

    def ready(self):
        from core.workflow_signals import register_workflow_guards

        register_workflow_guards()
