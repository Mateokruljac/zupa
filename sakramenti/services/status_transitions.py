"""Domenske naredbe za potvrdu, zaključavanje, poništenje i ispravak."""
from __future__ import annotations

import uuid

from django.core.exceptions import ValidationError
from django.db import transaction

from core.workflows import perform_transition
from pastoral.services.resource_availability import reserve_sacramental_event
from django_multitenant.schema import with_tenant_schema
from isprave.models import RegisterEntry
from sakramenti.models import EventParticipant, SacramentalEvent


def _copy_concrete_values(instance, *, excluded=()):
    excluded_names = {'id', 'pk', 'created_at', 'updated_at', *excluded}
    values = {}
    for field in instance._meta.concrete_fields:
        if field.primary_key or field.name in excluded_names:
            continue
        values[field.attname] = getattr(instance, field.attname)
    return values


def _copy_event_dependants(original, correction):
    for participant in original.participants.all():
        EventParticipant.objects.create(
            **_copy_concrete_values(participant, excluded=('event',)),
            event=correction,
        )
    for related in original._meta.related_objects:
        if not related.one_to_one or related.get_accessor_name() == 'register_entry':
            continue
        try:
            detail = getattr(original, related.get_accessor_name())
        except related.related_model.DoesNotExist:
            continue
        related.related_model.objects.create(
            **_copy_concrete_values(detail, excluded=(related.field.name,)),
            **{related.field.name: correction},
        )


@transaction.atomic
@with_tenant_schema
def create_sacramental_event_correction(
    event: SacramentalEvent,
    *,
    reason: str,
    actor=None,
) -> SacramentalEvent:
    """Zaključani zapis ostavlja netaknutim i otvara povezani nacrt ispravka."""
    reason = str(reason or '').strip()
    if not reason:
        raise ValidationError({'reason': 'Razlog ispravka je obvezan.'})
    original = SacramentalEvent.objects.select_for_update().get(pk=event.pk)
    if original.status != SacramentalEvent.Status.LOCKED:
        raise ValidationError('Ispravak se otvara samo iz zaključanog zapisa.')

    correction_identifier = (
        f'{original.public_identifier or original.pk}-corr-{uuid.uuid4().hex[:8]}'
    )[:160]
    correction = SacramentalEvent.objects.create(
        **_copy_concrete_values(
            original,
            excluded=(
                'status', 'public_identifier', 'previous_event',
                'correction_reason', 'created_by', 'updated_by',
            ),
        ),
        public_identifier=correction_identifier,
        status=SacramentalEvent.Status.DRAFT,
        previous_event=original,
        correction_reason=reason,
        created_by=actor if getattr(actor, 'is_authenticated', False) else None,
        updated_by=actor if getattr(actor, 'is_authenticated', False) else None,
    )
    _copy_event_dependants(original, correction)
    perform_transition(
        original,
        'mark_corrected',
        actor=actor,
        allow_internal=True,
        metadata={
            'source': 'correction_command',
            'correction_id': str(correction.pk),
            'reason': reason,
        },
    )
    reserve_sacramental_event(correction, actor=actor, confirm_warnings=True)
    return correction


@transaction.atomic
@with_tenant_schema
def create_register_entry_correction(
    entry: RegisterEntry,
    *,
    reason: str,
    actor=None,
) -> RegisterEntry:
    """Kreira novi događaj i novi matični zapis povezan sa zaključanim izvornikom."""
    original = RegisterEntry.objects.select_for_update().select_related('event').get(
        pk=entry.pk
    )
    if original.status != RegisterEntry.Status.LOCKED:
        raise ValidationError('Ispravak se otvara samo iz zaključanog matičnog upisa.')
    correction_event = create_sacramental_event_correction(
        original.event,
        reason=reason,
        actor=actor,
    )
    correction = RegisterEntry.objects.create(
        **_copy_concrete_values(
            original,
            excluded=(
                'status', 'event', 'previous_entry', 'correction_reason',
                'entry_number', 'entry_reference', 'created_by', 'updated_by',
            ),
        ),
        event=correction_event,
        previous_entry=original,
        correction_reason=str(reason).strip(),
        entry_number=None,
        entry_reference=f'{original.entry_reference}-ispravak'.strip('-'),
        status=RegisterEntry.Status.DRAFT,
        created_by=actor if getattr(actor, 'is_authenticated', False) else None,
        updated_by=actor if getattr(actor, 'is_authenticated', False) else None,
    )
    perform_transition(
        original,
        'mark_corrected',
        actor=actor,
        allow_internal=True,
        metadata={
            'source': 'correction_command',
            'correction_id': str(correction.pk),
            'reason': str(reason).strip(),
        },
    )
    return correction
