"""Zajedničke Celery baze za eksplicitno odabrane poslovne taskove."""
from __future__ import annotations

import inspect
import logging

from celery import Task

from core.background_task_failures import record_background_task_failure


logger = logging.getLogger(__name__)


class TenantFailureLoggingTask(Task):
    """Bilježi samo konačni FAILURE i nikada ne sprema cijele argumente."""

    abstract = True
    failure_context_keys = ()
    failure_context_count_keys = {}

    def _bound_arguments(self, args, kwargs) -> dict:
        try:
            return dict(
                inspect.signature(self.run)
                .bind_partial(*args, **kwargs)
                .arguments
            )
        except (TypeError, ValueError):
            return dict(kwargs or {})

    def _safe_failure_context(self, arguments: dict) -> dict:
        context = {
            key: arguments[key]
            for key in self.failure_context_keys
            if key in arguments
        }
        for source_key, count_key in self.failure_context_count_keys.items():
            value = arguments.get(source_key)
            if isinstance(value, (list, tuple, set, dict)):
                context[count_key] = len(value)
        return context

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        arguments = self._bound_arguments(args, kwargs)
        schema_name = arguments.get('schema_name')
        if not schema_name:
            headers = getattr(self.request, 'headers', None) or {}
            schema_name = headers.get('schema_name')

        try:
            record_background_task_failure(
                schema_name=schema_name,
                task_id=task_id,
                task_name=self.name,
                exception=exc,
                attempt_count=(getattr(self.request, 'retries', 0) or 0) + 1,
                safe_context=self._safe_failure_context(arguments),
            )
        except Exception:
            logger.exception(
                'Nije moguće spremiti evidenciju neuspjeha Celery taska %s.',
                self.name,
            )
        return super().on_failure(exc, task_id, args, kwargs, einfo)
