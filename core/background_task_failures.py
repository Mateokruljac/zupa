"""Sigurna pohrana konačnih pogrešaka odabranih pozadinskih poslova."""
from __future__ import annotations

import re

from django_tenants.utils import get_public_schema_name

from core.models import BackgroundTaskFailure
from django_multitenant.schema import run_in_tenant_schema


_EMAIL_PATTERN = re.compile(
    r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b',
)
_SECRET_PATTERN = re.compile(
    r'(?i)\b(password|passwd|token|secret|authorization|api[_-]?key)'
    r'\s*[:=]\s*([^\s,;]+)',
)
_MAX_ERROR_LENGTH = 2000
_MAX_CONTEXT_VALUE_LENGTH = 200


def redact_background_error(value) -> str:
    message = str(value or '').replace('\x00', '').strip()
    message = _EMAIL_PATTERN.sub('[email]', message)
    message = _SECRET_PATTERN.sub(r'\1=[redacted]', message)
    return message[:_MAX_ERROR_LENGTH] or 'Neodređena pogreška.'


def sanitize_failure_context(context: dict | None) -> dict:
    sanitized = {}
    for key, value in (context or {}).items():
        if isinstance(value, bool) or value is None:
            sanitized[str(key)[:80]] = value
        elif isinstance(value, (int, float)):
            sanitized[str(key)[:80]] = value
        elif isinstance(value, str):
            sanitized[str(key)[:80]] = redact_background_error(
                value,
            )[:_MAX_CONTEXT_VALUE_LENGTH]
    return sanitized


def record_background_task_failure(
    *,
    schema_name: str,
    task_id: str,
    task_name: str,
    exception: Exception,
    attempt_count: int,
    safe_context: dict | None = None,
) -> BackgroundTaskFailure | None:
    """Idempotentno zapiši neuspjeh; public schema nema tenant tablicu."""
    schema_name = str(schema_name or '').strip()
    if not schema_name or schema_name == get_public_schema_name():
        return None

    with run_in_tenant_schema(schema_name):
        failure, _created = BackgroundTaskFailure.objects.update_or_create(
            task_id=str(task_id)[:100],
            defaults={
                'task_name': str(task_name)[:200],
                'tenant_schema': schema_name[:63],
                'exception_type': type(exception).__name__[:200],
                'error_message': redact_background_error(exception),
                'safe_context': sanitize_failure_context(safe_context),
                'attempt_count': max(1, int(attempt_count or 1)),
                'is_resolved': False,
                'resolved_at': None,
                'resolved_by': None,
                'resolution_note': '',
            },
        )
        return failure
