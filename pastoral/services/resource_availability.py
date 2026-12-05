"""Domenski adapteri za zajednički raspored resursa Župe."""
from __future__ import annotations

from datetime import date, time

from core.models import ScheduleReservation
from core.scheduling import (
    ResourceUse,
    SchedulingConflict,
    reserve_resources,
    schedule_interval,
)


def _reject_mass_location_conflicts(
    *, calendar_date, start_time, starts_at, ends_at, location,
):
    if start_time is None or not location:
        return
    from liturgija.services.schedule_conflicts import concrete_mass_location_conflicts

    conflicts = concrete_mass_location_conflicts(
        calendar_date=calendar_date,
        start_time=start_time,
        duration_minutes=max(1, int((ends_at - starts_at).total_seconds() // 60)),
        location=location,
    )
    if conflicts:
        raise SchedulingConflict(conflicts)


def _level(timed: bool, timed_level: str) -> str:
    return timed_level if timed else ScheduleReservation.ConflictLevel.INFORMATION


def reserve_calendar_event(
    *,
    event_id: str,
    title: str,
    event_date: date,
    event_time: time | None,
    end_time: time | None,
    place: str,
    owner: str,
    actor=None,
    confirm_warnings=False,
):
    timed = event_time is not None
    starts_at, ends_at = schedule_interval(
        event_date,
        event_time,
        end_time=end_time,
    )
    _reject_mass_location_conflicts(
        calendar_date=event_date,
        start_time=event_time,
        starts_at=starts_at,
        ends_at=ends_at,
        location=place,
    )
    resources = []
    if place:
        resources.append(ResourceUse(
            'location', place, place,
            _level(timed, ScheduleReservation.ConflictLevel.HARD),
        ))
    if owner:
        resources.append(ResourceUse(
            'person', owner, owner,
            _level(timed, ScheduleReservation.ConflictLevel.WARNING),
        ))
    return reserve_resources(
        source_model='ured.parishcalendarevent',
        source_id=event_id,
        title=title,
        starts_at=starts_at,
        ends_at=ends_at,
        resources=resources,
        actor=actor,
        confirm_warnings=confirm_warnings,
        metadata={'kind': 'calendar_event'},
    )


def reserve_pastoral_visit(
    *,
    visit_id: str,
    title: str,
    scheduled_on: date,
    scheduled_time: time | None,
    duration_minutes: int,
    address: str,
    priest: str,
    actor=None,
    confirm_warnings=False,
):
    timed = scheduled_time is not None
    starts_at, ends_at = schedule_interval(
        scheduled_on,
        scheduled_time,
        duration_minutes=duration_minutes,
    )
    _reject_mass_location_conflicts(
        calendar_date=scheduled_on,
        start_time=scheduled_time,
        starts_at=starts_at,
        ends_at=ends_at,
        location=address,
    )
    resources = []
    if priest:
        resources.append(ResourceUse(
            'person', priest, priest,
            _level(timed, ScheduleReservation.ConflictLevel.HARD),
        ))
    if address:
        resources.append(ResourceUse(
            'location', address, address,
            ScheduleReservation.ConflictLevel.INFORMATION,
        ))
    return reserve_resources(
        source_model='zupa_vjernici.pastoralvisit',
        source_id=visit_id,
        title=title,
        starts_at=starts_at,
        ends_at=ends_at,
        resources=resources,
        actor=actor,
        confirm_warnings=confirm_warnings,
        metadata={'kind': 'pastoral_visit'},
    )


def reserve_sacramental_event(event, *, actor=None, confirm_warnings=False):
    if event.event_date is None:
        return []
    timed = event.event_time is not None
    starts_at, ends_at = schedule_interval(
        event.event_date,
        event.event_time,
        duration_minutes=event.duration_minutes,
    )
    _reject_mass_location_conflicts(
        calendar_date=event.event_date,
        start_time=event.event_time,
        starts_at=starts_at,
        ends_at=ends_at,
        location=event.place_name,
    )
    resources = []
    if event.place_name:
        resources.append(ResourceUse(
            'location', event.place_name, event.place_name,
            _level(timed, ScheduleReservation.ConflictLevel.HARD),
        ))
    minister_key = str(event.minister_id or event.minister_name or '')
    minister_label = event.minister_name or (
        str(event.minister) if event.minister_id else ''
    )
    if minister_key:
        resources.append(ResourceUse(
            'person', minister_key, minister_label or minister_key,
            _level(timed, ScheduleReservation.ConflictLevel.HARD),
        ))
    return reserve_resources(
        source_model='sakramenti.sacramentalevent',
        source_id=str(event.pk),
        title=str(event),
        starts_at=starts_at,
        ends_at=ends_at,
        resources=resources,
        actor=actor,
        confirm_warnings=confirm_warnings,
        metadata={
            'kind': 'sacramental_event',
            'eventType': event.event_type,
            'publicIdentifier': event.public_identifier,
        },
    )


def reserve_formation_ceremony(program_year, *, actor=None):
    if program_year.ceremony_date is None or not program_year.celebrant_name:
        return []
    starts_at, ends_at = schedule_interval(program_year.ceremony_date, None)
    return reserve_resources(
        source_model='sakramenti.formationprogramyear',
        source_id=str(program_year.pk),
        title=str(program_year),
        starts_at=starts_at,
        ends_at=ends_at,
        resources=[ResourceUse(
            'person',
            program_year.celebrant_name,
            program_year.celebrant_name,
            ScheduleReservation.ConflictLevel.INFORMATION,
        )],
        actor=actor,
        confirm_warnings=True,
        metadata={'kind': 'formation_ceremony', 'dateOnly': True},
    )
