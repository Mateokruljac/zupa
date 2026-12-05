"""Zaštita od zaobilaženja domenskih naredbi običnim ``model.save()`` pozivom."""
from __future__ import annotations

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db.models.signals import pre_save

from core.workflows import WORKFLOW_DEFINITIONS


def _reject_direct_status_change(sender, instance, raw=False, **kwargs):
    if raw or instance._state.adding or getattr(
        instance, '_workflow_transition_in_progress', False
    ):
        return
    definition = WORKFLOW_DEFINITIONS.get(sender._meta.label_lower)
    if definition is None:
        return
    previous_status = sender._default_manager.filter(pk=instance.pk).values_list(
        definition.status_field,
        flat=True,
    ).first()
    current_status = getattr(instance, definition.status_field)
    if previous_status is not None and previous_status != current_status:
        raise ValidationError({
            definition.status_field: (
                'Status se ne mijenja izravnim spremanjem. Upotrijebite '
                'deklariranu domensku naredbu.'
            ),
        })


def register_workflow_guards():
    for model_label in WORKFLOW_DEFINITIONS:
        model = apps.get_model(model_label)
        pre_save.connect(
            _reject_direct_status_change,
            sender=model,
            weak=False,
            dispatch_uid=f'workflow-status-guard:{model_label}',
        )
