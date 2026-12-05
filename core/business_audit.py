"""Jedinstveni servis za siguran i nepromjenjiv poslovni audit."""
from __future__ import annotations

import re
import uuid

from django.core.exceptions import ValidationError

from core.models import WorkflowAuditEvent
from django_multitenant.schema import with_tenant_schema


_SENSITIVE_KEY_PATTERN = re.compile(
    r'(?i)(password|passwd|token|secret|authorization|credential|api[_-]?key|'
    r'payload|content|document|body|email|phone|address|otp|code)',
)
_EMAIL_PATTERN = re.compile(
    r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b',
)
_MAX_STRING_LENGTH = 300
_MAX_COLLECTION_LENGTH = 50

_CHANNEL_ALIASES = {
    'public_portal': WorkflowAuditEvent.Channel.PORTAL,
    'portal': WorkflowAuditEvent.Channel.PORTAL,
    'api': WorkflowAuditEvent.Channel.API,
    'django_admin': WorkflowAuditEvent.Channel.ADMIN,
    'admin': WorkflowAuditEvent.Channel.ADMIN,
    'admin_import': WorkflowAuditEvent.Channel.IMPORT,
    'import': WorkflowAuditEvent.Channel.IMPORT,
    'export': WorkflowAuditEvent.Channel.IMPORT,
    'task': WorkflowAuditEvent.Channel.TASK,
    'celery': WorkflowAuditEvent.Channel.TASK,
    'internal': WorkflowAuditEvent.Channel.INTERNAL,
    'operational_store_compatibility': WorkflowAuditEvent.Channel.INTERNAL,
}


def _safe_value(value, *, depth: int = 0):
    if depth > 2:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, str):
        return _EMAIL_PATTERN.sub('[email]', value)[:_MAX_STRING_LENGTH]
    if isinstance(value, (list, tuple, set)):
        return [
            safe_item
            for item in list(value)[:_MAX_COLLECTION_LENGTH]
            if (safe_item := _safe_value(item, depth=depth + 1)) is not None
        ]
    if isinstance(value, dict):
        return sanitize_audit_metadata(value, depth=depth + 1)
    return str(type(value).__name__)


def sanitize_audit_metadata(metadata: dict | None, *, depth: int = 0) -> dict:
    sanitized = {}
    for raw_key, value in list((metadata or {}).items())[:_MAX_COLLECTION_LENGTH]:
        key = str(raw_key)[:80]
        if _SENSITIVE_KEY_PATTERN.search(key):
            continue
        safe_value = _safe_value(value, depth=depth)
        if safe_value is not None:
            sanitized[key] = safe_value
    return sanitized


def sanitize_changed_fields(field_names) -> list[str]:
    sanitized = []
    seen = set()
    for raw_name in field_names or ():
        field_name = str(raw_name).strip()[:100]
        if not field_name or field_name in seen:
            continue
        seen.add(field_name)
        sanitized.append(field_name)
    return sanitized[:_MAX_COLLECTION_LENGTH]


def normalized_audit_channel(channel: str) -> str:
    return str(_CHANNEL_ALIASES.get(
        str(channel or '').strip(),
        WorkflowAuditEvent.Channel.INTERNAL,
    ))


@with_tenant_schema
def record_business_event(
    *,
    event_type: str,
    instance=None,
    model_label: str = '',
    target_id: str = '',
    actor=None,
    channel: str = WorkflowAuditEvent.Channel.INTERNAL,
    outcome: str = WorkflowAuditEvent.Outcome.SUCCESS,
    changed_fields=(),
    source_status: str = '',
    target_status: str = '',
    correlation_id=None,
    metadata: dict | None = None,
) -> WorkflowAuditEvent:
    """Zapiši poslovno smislen događaj bez spremanja vrijednosti polja."""
    if instance is not None:
        model_label = instance._meta.label_lower
        target_id = str(instance.pk)
    event_type = str(event_type or '').strip()
    if not event_type:
        raise ValidationError('Vrsta audit događaja je obvezna.')
    if not model_label or not target_id:
        raise ValidationError('Ciljni poslovni objekt audita je obvezan.')
    if outcome not in WorkflowAuditEvent.Outcome.values:
        raise ValidationError('Ishod audit događaja nije valjan.')

    authenticated_actor = (
        actor
        if getattr(actor, 'is_authenticated', False)
        and getattr(actor, 'is_active', False)
        else None
    )
    safe_metadata = sanitize_audit_metadata(metadata)
    original_channel = str(channel or '').strip()
    normalized_channel = normalized_audit_channel(original_channel)
    if original_channel and original_channel != normalized_channel:
        safe_metadata.setdefault('source', original_channel[:80])

    return WorkflowAuditEvent.objects.create(
        actor=authenticated_actor,
        model_label=str(model_label)[:120],
        target_id=str(target_id)[:100],
        action=event_type[:80],
        source_status=str(source_status or '')[:80],
        target_status=str(target_status or '')[:80],
        correlation_id=correlation_id or uuid.uuid4(),
        channel=normalized_channel,
        outcome=outcome,
        changed_fields=sanitize_changed_fields(changed_fields),
        metadata=safe_metadata,
    )
