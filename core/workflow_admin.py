"""Django admin adapter za domenske statusne naredbe."""
from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError

from core.workflows import perform_transition, workflow_definition


class WorkflowAdminMixin:
    """Status je readonly; admin nudi samo akcije dopuštene matricom."""

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        definition = workflow_definition(self.model)
        if definition and definition.status_field not in readonly:
            readonly.append(definition.status_field)
        return tuple(readonly)

    def get_actions(self, request):
        actions = super().get_actions(request)
        definition = workflow_definition(self.model)
        if definition is None:
            return actions
        for rule in definition.transitions:
            if rule.internal_only:
                continue
            action_name = f'workflow_{rule.action}'
            actions[action_name] = (
                self._workflow_action(rule.action),
                action_name,
                rule.label,
            )
        return actions

    def _workflow_action(self, action_name):
        def execute(model_admin, request, queryset):
            changed = 0
            errors = []
            for instance in queryset:
                try:
                    perform_transition(
                        instance,
                        action_name,
                        actor=request.user,
                        metadata={'source': 'django_admin'},
                    )
                    changed += 1
                except (ValidationError, PermissionDenied) as error:
                    detail = '; '.join(
                        error.messages
                        if isinstance(error, ValidationError)
                        else [str(error)]
                    )
                    errors.append(f'{instance}: {detail}')
            if changed:
                model_admin.message_user(
                    request,
                    f'Promijenjeno zapisa: {changed}.',
                    level=messages.SUCCESS,
                )
            if errors:
                model_admin.message_user(
                    request,
                    ' | '.join(errors),
                    level=messages.ERROR,
                )
        execute.__name__ = f'workflow_{action_name}'
        return execute
