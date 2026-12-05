"""Transakcijska provjera dostupnosti osoba, lokacija i drugih resursa."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.models import ScheduleReservation, SchedulingResource


LEVEL_ORDER = {
    ScheduleReservation.ConflictLevel.INFORMATION: 0,
    ScheduleReservation.ConflictLevel.WARNING: 1,
    ScheduleReservation.ConflictLevel.HARD: 2,
}


@dataclass(frozen=True)
class ResourceUse:
    resource_type: str
    key: str
    label: str
    conflict_level: str


class SchedulingConflict(ValidationError):
    def __init__(self, conflicts: list[dict], *, confirmation_required=False):
        self.conflicts = conflicts
        self.confirmation_required = confirmation_required
        if confirmation_required:
            message = 'Termin se preklapa s postojećim zapisom. Potvrdite upozorenje.'
        else:
            message = 'Termin nije dostupan zbog zabranjene vremenske kolizije.'
        super().__init__(message)


def normalize_resource_key(value) -> str:
    decomposed = unicodedata.normalize('NFKD', str(value or ''))
    without_accents = ''.join(
        character for character in decomposed
        if not unicodedata.combining(character)
    )
    return ' '.join(without_accents.casefold().split())


def schedule_interval(
    calendar_date: date,
    start_time: time | None,
    *,
    end_time: time | None = None,
    duration_minutes: int = 60,
) -> tuple[datetime, datetime]:
    """Pretvori lokalni datum/sat u timezone-aware poluotvoreni interval."""
    current_timezone = timezone.get_current_timezone()
    if start_time is None:
        starts_at = timezone.make_aware(
            datetime.combine(calendar_date, time.min),
            current_timezone,
        )
        return starts_at, starts_at + timedelta(days=1)
    starts_at = timezone.make_aware(
        datetime.combine(calendar_date, start_time),
        current_timezone,
    )
    if end_time is not None:
        ends_at = timezone.make_aware(
            datetime.combine(calendar_date, end_time),
            current_timezone,
        )
        if ends_at <= starts_at:
            raise ValidationError({'end_time': 'Završetak mora biti nakon početka.'})
        return starts_at, ends_at
    return starts_at, starts_at + timedelta(minutes=max(1, int(duration_minutes or 60)))


def _combined_level(candidate_level: str, existing_level: str) -> str:
    """Manje stroga strana određuje par (neprecizan zapis ne smije blokirati)."""
    return min(
        (candidate_level, existing_level),
        key=lambda level: LEVEL_ORDER[level],
    )


def _conflict_payload(
    resource: SchedulingResource,
    reservation: ScheduleReservation,
    candidate_level: str,
) -> dict:
    return {
        'level': _combined_level(candidate_level, reservation.conflict_level),
        'resourceType': resource.resource_type,
        'resourceKey': resource.normalized_key,
        'resourceLabel': resource.label,
        'existing': {
            'sourceModel': reservation.source_model,
            'sourceId': reservation.source_id,
            'title': reservation.title,
            'startsAt': reservation.starts_at.isoformat(),
            'endsAt': reservation.ends_at.isoformat(),
        },
    }


@transaction.atomic
def reserve_resources(
    *,
    source_model: str,
    source_id: str,
    title: str,
    starts_at: datetime,
    ends_at: datetime,
    resources: list[ResourceUse],
    actor=None,
    confirm_warnings: bool = False,
    metadata: dict | None = None,
) -> list[dict]:
    """Zaključaj resurse, provjeri preklop i zamijeni rezervacije izvora."""
    source_id = str(source_id)
    old_reservations = list(
        ScheduleReservation.objects.filter(
            source_model=source_model,
            source_id=source_id,
        ).select_related('resource')
    )
    requested = {
        (use.resource_type, normalize_resource_key(use.key)): use
        for use in resources
        if normalize_resource_key(use.key)
    }
    resource_keys = set(requested) | {
        (row.resource.resource_type, row.resource.normalized_key)
        for row in old_reservations
    }
    resource_rows = {}
    for resource_type, normalized_key in sorted(resource_keys):
        requested_use = requested.get((resource_type, normalized_key))
        resource, _created = SchedulingResource.objects.get_or_create(
            resource_type=resource_type,
            normalized_key=normalized_key,
            defaults={
                'label': requested_use.label if requested_use else normalized_key,
            },
        )
        resource_rows[(resource_type, normalized_key)] = resource

    locked_resources = list(
        SchedulingResource.objects.select_for_update().filter(
            pk__in=[row.pk for row in resource_rows.values()]
        ).order_by('resource_type', 'normalized_key')
    )
    locked_by_key = {
        (row.resource_type, row.normalized_key): row
        for row in locked_resources
    }
    conflicts = []
    for resource_key, use in requested.items():
        resource = locked_by_key[resource_key]
        overlaps = resource.reservations.filter(
            starts_at__lt=ends_at,
            ends_at__gt=starts_at,
        ).exclude(source_model=source_model, source_id=source_id)
        conflicts.extend(
            _conflict_payload(resource, reservation, use.conflict_level)
            for reservation in overlaps
        )

    hard_conflicts = [item for item in conflicts if item['level'] == 'hard']
    warning_conflicts = [item for item in conflicts if item['level'] == 'warning']
    if hard_conflicts:
        raise SchedulingConflict(hard_conflicts)
    if warning_conflicts and not confirm_warnings:
        raise SchedulingConflict(warning_conflicts, confirmation_required=True)

    ScheduleReservation.objects.filter(
        source_model=source_model,
        source_id=source_id,
    ).delete()
    authenticated_actor = actor if getattr(actor, 'is_authenticated', False) else None
    for resource_key, use in requested.items():
        ScheduleReservation.objects.create(
            resource=locked_by_key[resource_key],
            starts_at=starts_at,
            ends_at=ends_at,
            conflict_level=use.conflict_level,
            source_model=source_model,
            source_id=source_id,
            title=title,
            metadata=dict(metadata or {}),
            override_confirmed_by=(
                authenticated_actor if warning_conflicts and confirm_warnings else None
            ),
        )
    return conflicts


@transaction.atomic
def release_resources(*, source_model: str, source_id: str) -> None:
    reservations = ScheduleReservation.objects.filter(
        source_model=source_model,
        source_id=str(source_id),
    ).select_related('resource')
    resource_ids = list(reservations.values_list('resource_id', flat=True))
    list(
        SchedulingResource.objects.select_for_update().filter(
            pk__in=resource_ids
        ).order_by('resource_type', 'normalized_key')
    )
    reservations.delete()
