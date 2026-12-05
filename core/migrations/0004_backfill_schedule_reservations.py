"""Popuni zajednički indeks iz postojećih poslovnih termina."""
from datetime import datetime, time, timedelta
import unicodedata

from django.db import migrations
from django.utils import timezone


def _normalize(value):
    decomposed = unicodedata.normalize('NFKD', str(value or ''))
    return ' '.join(
        ''.join(
            character for character in decomposed
            if not unicodedata.combining(character)
        ).casefold().split()
    )


def _interval(calendar_date, start_time, *, end_time=None, duration=60):
    current_timezone = timezone.get_current_timezone()
    starts_at = timezone.make_aware(
        datetime.combine(calendar_date, start_time or time.min),
        current_timezone,
    )
    if start_time is None:
        return starts_at, starts_at + timedelta(days=1)
    if end_time is not None:
        candidate_end = timezone.make_aware(
            datetime.combine(calendar_date, end_time),
            current_timezone,
        )
        if candidate_end > starts_at:
            return starts_at, candidate_end
    return starts_at, starts_at + timedelta(minutes=max(1, int(duration or 60)))


def backfill_schedule_reservations(apps, schema_editor):
    SchedulingResource = apps.get_model('core', 'SchedulingResource')
    ScheduleReservation = apps.get_model('core', 'ScheduleReservation')
    ParishCalendarEvent = apps.get_model('ured', 'ParishCalendarEvent')
    PastoralVisit = apps.get_model('zupa_vjernici', 'PastoralVisit')
    SacramentalEvent = apps.get_model('sakramenti', 'SacramentalEvent')
    FormationProgramYear = apps.get_model('sakramenti', 'FormationProgramYear')

    def reserve(*, source_model, source_id, title, starts_at, ends_at, uses, metadata):
        for resource_type, raw_key, label, conflict_level in uses:
            normalized_key = _normalize(raw_key)
            if not normalized_key:
                continue
            resource, _created = SchedulingResource.objects.get_or_create(
                resource_type=resource_type,
                normalized_key=normalized_key,
                defaults={
                    'unified_key': f'{resource_type}::{normalized_key}',
                    'label': label or str(raw_key),
                },
            )
            ScheduleReservation.objects.update_or_create(
                resource=resource,
                source_model=source_model,
                source_id=str(source_id),
                defaults={
                    'starts_at': starts_at,
                    'ends_at': ends_at,
                    'conflict_level': conflict_level,
                    'title': title,
                    'metadata': metadata,
                },
            )

    for event in ParishCalendarEvent.objects.exclude(event_date=None).iterator():
        starts_at, ends_at = _interval(
            event.event_date,
            event.event_time,
            end_time=event.end_time,
        )
        level = 'hard' if event.event_time else 'information'
        reserve(
            source_model='ured.parishcalendarevent',
            source_id=event.public_identifier,
            title=event.title,
            starts_at=starts_at,
            ends_at=ends_at,
            uses=[
                ('location', event.place, event.place, level),
                (
                    'person', event.owner, event.owner,
                    'warning' if event.event_time else 'information',
                ),
            ],
            metadata={'kind': 'calendar_event', 'backfilled': True},
        )

    for visit in PastoralVisit.objects.exclude(scheduled_on=None).iterator():
        starts_at, ends_at = _interval(
            visit.scheduled_on,
            visit.scheduled_time,
            duration=visit.duration_minutes,
        )
        reserve(
            source_model='zupa_vjernici.pastoralvisit',
            source_id=visit.public_identifier,
            title=visit.person_name,
            starts_at=starts_at,
            ends_at=ends_at,
            uses=[
                (
                    'person', visit.priest, visit.priest,
                    'hard' if visit.scheduled_time else 'information',
                ),
                ('location', visit.address, visit.address, 'information'),
            ],
            metadata={'kind': 'pastoral_visit', 'backfilled': True},
        )

    active_events = SacramentalEvent.objects.exclude(event_date=None).exclude(
        status__in=('cancelled', 'corrected'),
    )
    for event in active_events.iterator():
        starts_at, ends_at = _interval(
            event.event_date,
            event.event_time,
            duration=event.duration_minutes,
        )
        level = 'hard' if event.event_time else 'information'
        minister_key = str(event.minister_id or event.minister_name or '')
        minister_label = event.minister_name or minister_key
        reserve(
            source_model='sakramenti.sacramentalevent',
            source_id=event.pk,
            title=f'{event.event_type} · {event.public_identifier}',
            starts_at=starts_at,
            ends_at=ends_at,
            uses=[
                ('location', event.place_name, event.place_name, level),
                ('person', minister_key, minister_label, level),
            ],
            metadata={
                'kind': 'sacramental_event',
                'eventType': event.event_type,
                'publicIdentifier': event.public_identifier,
                'backfilled': True,
            },
        )

    formation_years = FormationProgramYear.objects.exclude(
        ceremony_date=None,
    ).exclude(celebrant_name='')
    for program_year in formation_years.iterator():
        starts_at, ends_at = _interval(program_year.ceremony_date, None)
        reserve(
            source_model='sakramenti.formationprogramyear',
            source_id=program_year.pk,
            title=f'{program_year.program_type} · {program_year.year}',
            starts_at=starts_at,
            ends_at=ends_at,
            uses=[(
                'person', program_year.celebrant_name,
                program_year.celebrant_name, 'information',
            )],
            metadata={
                'kind': 'formation_ceremony',
                'dateOnly': True,
                'backfilled': True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0003_scheduling_resources'),
        ('ured', '0003_parishcalendarevent_schedule_fields'),
        ('zupa_vjernici', '0005_pastoralvisit_schedule_fields'),
        ('sakramenti', '0010_sacramentalevent_schedule_fields'),
        ('liturgija', '0004_massscheduleslot_duration'),
    ]

    operations = [
        migrations.RunPython(backfill_schedule_reservations, migrations.RunPython.noop),
    ]
