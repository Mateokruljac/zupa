"""Kolizije ponavljajućih termina misa."""
from __future__ import annotations

from datetime import date

from core.scheduling import _combined_level, normalize_resource_key
from core.models import ScheduleReservation
from django.utils import timezone
from liturgija.models import MassScheduleSlot
from liturgija.services.mass_records import mass_schedule_slot_as_legacy_record
from liturgija.services.mass_schedule import _weekdays, get_masses_for_date


def _minute_of_day(raw_value) -> int | None:
    try:
        hour, minute = str(raw_value or '').split(':')[:2]
        return int(hour) * 60 + int(minute)
    except (TypeError, ValueError):
        return None


def _date_ranges_overlap(first: dict, second: dict) -> bool:
    first_start = date.fromisoformat(first['validFrom']) if first.get('validFrom') else date.min
    first_end = date.fromisoformat(first['validUntil']) if first.get('validUntil') else date.max
    second_start = date.fromisoformat(second['validFrom']) if second.get('validFrom') else date.min
    second_end = date.fromisoformat(second['validUntil']) if second.get('validUntil') else date.max
    return first_start <= second_end and second_start <= first_end


def recurring_mass_conflicts(candidate: dict, existing_slots: list[dict]) -> list[dict]:
    if candidate.get('noMass'):
        return []
    candidate_start = _minute_of_day(candidate.get('time'))
    if candidate_start is None:
        return []
    candidate_end = candidate_start + max(1, int(candidate.get('durationMinutes') or 60))
    candidate_weekdays = set(_weekdays(candidate))
    conflicts = []
    for existing in existing_slots:
        if existing.get('id') == candidate.get('id') or existing.get('noMass'):
            continue
        if not candidate_weekdays.intersection(_weekdays(existing)):
            continue
        if not _date_ranges_overlap(candidate, existing):
            continue
        existing_start = _minute_of_day(existing.get('time'))
        if existing_start is None:
            continue
        existing_end = existing_start + max(
            1, int(existing.get('durationMinutes') or 60)
        )
        if candidate_start >= existing_end or existing_start >= candidate_end:
            continue
        candidate_location = normalize_resource_key(candidate.get('location'))
        existing_location = normalize_resource_key(existing.get('location'))
        same_known_location = bool(
            candidate_location
            and existing_location
            and candidate_location == existing_location
        )
        conflicts.append({
            'level': 'hard' if same_known_location else 'information',
            'resourceType': 'location',
            'resourceLabel': candidate.get('location') or existing.get('location') or '',
            'existing': {
                'sourceModel': 'liturgija.massscheduleslot',
                'sourceId': str(existing.get('id') or ''),
                'title': f"Misa {existing.get('day') or ''} {existing.get('time') or ''}".strip(),
            },
        })
    return conflicts


def concrete_mass_location_conflicts(
    *,
    calendar_date: date,
    start_time,
    duration_minutes: int,
    location: str,
) -> list[dict]:
    normalized_location = normalize_resource_key(location)
    candidate_start = _minute_of_day(start_time)
    if not normalized_location or candidate_start is None:
        return []
    candidate_end = candidate_start + max(1, int(duration_minutes or 60))
    schedule = {
        'massSchedule': [
            mass_schedule_slot_as_legacy_record(slot)
            for slot in MassScheduleSlot.objects.all()
        ],
        'massExceptions': [],
    }
    conflicts = []
    for mass in get_masses_for_date(schedule, calendar_date.isoformat()):
        if normalize_resource_key(mass.get('location')) != normalized_location:
            continue
        mass_start = _minute_of_day(mass.get('time'))
        if mass_start is None:
            continue
        mass_end = mass_start + max(1, int(mass.get('durationMinutes') or 60))
        if candidate_start >= mass_end or mass_start >= candidate_end:
            continue
        conflicts.append({
            'level': 'hard',
            'resourceType': 'location',
            'resourceLabel': location,
            'existing': {
                'sourceModel': 'liturgija.massscheduleslot',
                'sourceId': str(mass.get('scheduleId') or ''),
                'title': f"Misa {mass.get('time') or ''}".strip(),
            },
        })
    return conflicts


def reservation_conflicts_for_recurring_mass(candidate: dict) -> list[dict]:
    location = normalize_resource_key(candidate.get('location'))
    start = _minute_of_day(candidate.get('time'))
    if not location or start is None or candidate.get('noMass'):
        return []
    end = start + max(1, int(candidate.get('durationMinutes') or 60))
    weekdays = set(_weekdays(candidate))
    valid_from = date.fromisoformat(candidate['validFrom']) if candidate.get('validFrom') else date.min
    valid_until = date.fromisoformat(candidate['validUntil']) if candidate.get('validUntil') else date.max
    reservations = ScheduleReservation.objects.filter(
        resource__resource_type='location',
        resource__normalized_key=location,
    ).select_related('resource')
    conflicts = []
    for reservation in reservations:
        local_start = timezone.localtime(reservation.starts_at).replace(tzinfo=None)
        local_end = timezone.localtime(reservation.ends_at).replace(tzinfo=None)
        reservation_date = local_start.date()
        js_weekday = (reservation_date.weekday() + 1) % 7
        if reservation_date < valid_from or reservation_date > valid_until:
            continue
        if js_weekday not in weekdays:
            continue
        reservation_start = local_start.hour * 60 + local_start.minute
        reservation_end = reservation_start + max(
            1,
            int((local_end - local_start).total_seconds() // 60),
        )
        if start >= reservation_end or reservation_start >= end:
            continue
        conflicts.append({
            'level': _combined_level(
                ScheduleReservation.ConflictLevel.HARD,
                reservation.conflict_level,
            ),
            'resourceType': 'location',
            'resourceLabel': reservation.resource.label,
            'existing': {
                'sourceModel': reservation.source_model,
                'sourceId': reservation.source_id,
                'title': reservation.title,
            },
        })
    return conflicts
