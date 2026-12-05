"""API mutacije za raspored misa i župni listić.

Pišu direktno u ORM; ``parish_data`` se osvježi iz baze za JSON odgovor.
"""
from __future__ import annotations

from core.workflows import available_transition_payloads, perform_transition
from liturgija.models import BulletinIssue, MassScheduleSlot
from liturgija.services.mass_records import (
    bulletin_issue_as_legacy_record,
    bulletin_issue_field_defaults_from_legacy,
    mass_schedule_slot_as_legacy_record,
    mass_schedule_slot_field_defaults_from_legacy,
    parse_optional_uuid,
)
from liturgija.services.schedule_conflicts import (
    recurring_mass_conflicts,
    reservation_conflicts_for_recurring_mass,
)


def _reload_mass_schedule(data: dict) -> None:
    data['massSchedule'] = [
        mass_schedule_slot_as_legacy_record(slot)
        for slot in MassScheduleSlot.objects.all()
    ]


def _reload_listic_issues(data: dict, actor=None) -> None:
    data['zupniListicIssues'] = []
    for issue in BulletinIssue.objects.all():
        record = bulletin_issue_as_legacy_record(issue)
        record['allowedActions'] = available_transition_payloads(issue, actor=actor)
        data['zupniListicIssues'].append(record)


def upsert_mass_schedule(data: dict, action_payload: dict, actor=None) -> dict:
    """Ažuriraj termin po ``id`` ili kreiraj novi (UUID PK odmah)."""
    fields = dict(action_payload.get('fields') or action_payload)
    schedule_id = action_payload.get('id')

    field_defaults = mass_schedule_slot_field_defaults_from_legacy(fields)
    candidate = {
        'id': schedule_id,
        'day': field_defaults['day_label'],
        'time': field_defaults['mass_time'],
        'durationMinutes': field_defaults['duration_minutes'],
        'weekdays': field_defaults['weekdays'],
        'location': field_defaults['location'],
        'validFrom': field_defaults['valid_from'].isoformat() if field_defaults['valid_from'] else '',
        'validUntil': field_defaults['valid_until'].isoformat() if field_defaults['valid_until'] else '',
        'noMass': field_defaults['no_mass'],
    }
    conflicts = recurring_mass_conflicts(
        candidate,
        [mass_schedule_slot_as_legacy_record(slot) for slot in MassScheduleSlot.objects.filter()],
    )
    conflicts.extend(reservation_conflicts_for_recurring_mass(candidate))
    hard_conflicts = [conflict for conflict in conflicts if conflict['level'] == 'hard']
    if hard_conflicts:
        return {
            'ok': False,
            'error': 'resource_unavailable',
            'conflicts': hard_conflicts,
        }

    if schedule_id:
        slot = MassScheduleSlot.objects.filter(
            pk=parse_optional_uuid(schedule_id),
        ).first()
        if slot is None:
            return {'ok': False, 'error': 'not_found'}
        for field_name, field_value in field_defaults.items():
            setattr(slot, field_name, field_value)
        slot.save()
    else:
        slot = MassScheduleSlot(
            **field_defaults,
        )
        slot.save()

    _reload_mass_schedule(data)
    return {
        'ok': True,
        'item': mass_schedule_slot_as_legacy_record(slot),
        'conflicts': conflicts,
    }


def delete_mass_schedule(data: dict, action_payload: dict, actor=None) -> dict:
    """Obriši termin rasporeda."""
    pk = parse_optional_uuid(action_payload.get('id'))
    if pk:
        MassScheduleSlot.objects.filter(pk=pk).delete()
    _reload_mass_schedule(data)
    return {'ok': True}


def upsert_listic_issue(
    data: dict,
    action_payload: dict,
    settings: dict | None = None,
    actor=None,
) -> dict:
    """Spremi izdanje listića (update po UUID ili novo s ORM PK)."""
    from liturgija.services.zupni_listic import prepare_issue

    issue = prepare_issue(
        data,
        settings or {},
        dict(action_payload.get('issue') or action_payload),
    )
    defaults = bulletin_issue_field_defaults_from_legacy(issue)
    if defaults['week_start'] is None or defaults['week_end'] is None:
        return {'ok': False, 'error': 'invalid_week'}

    pk = parse_optional_uuid(issue.get('id'))
    bulletin = BulletinIssue.objects.filter(pk=pk).first() if pk else None
    desired_status = defaults.pop('status')
    if bulletin is None:
        bulletin = BulletinIssue(
            **defaults,
            status=BulletinIssue.Status.DRAFT,
        )
        bulletin.save()
    else:
        for field_name, field_value in defaults.items():
            setattr(bulletin, field_name, field_value)
        bulletin.save()

    if bulletin.status != desired_status:
        action_by_status_pair = {
            (BulletinIssue.Status.DRAFT, BulletinIssue.Status.PUBLISHED): 'publish',
            (BulletinIssue.Status.PUBLISHED, BulletinIssue.Status.WITHDRAWN): 'withdraw',
            (BulletinIssue.Status.WITHDRAWN, BulletinIssue.Status.DRAFT): 'reopen',
        }
        transition_action = action_by_status_pair.get((bulletin.status, desired_status))
        if transition_action is None:
            return {'ok': False, 'error': 'invalid_status_transition'}
        bulletin = perform_transition(
            bulletin,
            transition_action,
            actor=actor,
            metadata={'source': 'liturgical_api'},
        )

    _reload_listic_issues(data, actor=actor)
    return {'ok': True, 'item': bulletin_issue_as_legacy_record(bulletin)}


def render_listic_preview(
    data: dict,
    action_payload: dict,
    settings: dict | None = None,
    actor=None,
) -> dict:
    """HTML pretpregled bez spremanja izdanja."""
    from liturgija.services.zupni_listic import render_preview

    return render_preview(data, settings or {}, action_payload)


def delete_listic_issue(data: dict, action_payload: dict, actor=None) -> dict:
    """Ukloni izdanje listića po ``id``."""
    pk = parse_optional_uuid(action_payload.get('id'))
    if pk:
        bulletin = BulletinIssue.objects.filter(pk=pk).first()
        if bulletin:
            bulletin.delete()
    _reload_listic_issues(data, actor=actor)
    return {'ok': True}
