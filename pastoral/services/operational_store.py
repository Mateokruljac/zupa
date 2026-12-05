"""Učitavanje i spremanje operativnih kolekcija župe iz ORM-a.

Ovo je adapter, ne izvor istine. UI i dalje razgovara camelCase dictom
(bivši `Parish.data`). Čitanje SCD2 ide samo s otvorenih redova
(`Street.current`, `Household.current`). `Parish.data` se na spremanju prazni.

Nove poslovne kolone ne smiju ići u `payload`.
"""
from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from core.workflows import perform_transition, workflow_definition
from core.scheduling import release_resources
from django.db.models import Prefetch

from core.models import close_current_scd2_rows
from pastoral.models import Parish
from financije.models import (
    CashbookEntry,
    FinanceSettings,
    Invoice,
    ParishDebt,
)
from django_multitenant.schema import with_tenant_schema
from liturgija.models import (
    BulletinIssue,
    MassException,
    MassIntention,
    MassScheduleSlot,
)


from liturgija.services.mass_records import (
    bulletin_issue_as_legacy_record,
    bulletin_issue_field_defaults_from_legacy,
    mass_exception_as_legacy_record,
    mass_exception_field_defaults_from_legacy,
    mass_intention_as_legacy_record,
    mass_intention_field_defaults_from_legacy,
    mass_schedule_slot_as_legacy_record,
    mass_schedule_slot_field_defaults_from_legacy,
    parse_optional_uuid,
)
from liturgija.services.schedule_conflicts import (
    recurring_mass_conflicts,
    reservation_conflicts_for_recurring_mass,
)
from pastoral.services.resource_availability import (
    reserve_calendar_event,
    reserve_pastoral_visit,
)
from ured.services.office_records import (
    announcement_as_legacy_record,
    announcement_field_defaults_from_legacy,
    calendar_event_as_legacy_record,
    calendar_event_field_defaults_from_legacy,
    office_task_as_legacy_record,
    office_task_field_defaults_from_legacy,
    public_submission_as_legacy_record,
    public_submission_field_defaults_from_legacy,
)
from ured.models import (
    Announcement,
    Council,
    CouncilMembership,
    DocumentBinding,
    OfficeTask,
    ParishCalendarEvent,
    ParishFoundingDecree,
    PublicSubmission,
)
from ured.services.council_records import (
    council_as_legacy_record,
    decree_as_legacy_record,
    sync_council_from_legacy,
    sync_founding_decree_from_legacy,
)
from zupa_vjernici.models import Household, HouseholdMembership, PastoralVisit, Street
from zupa_vjernici.services.street_records import (
    street_as_legacy_record,
    street_field_defaults_from_legacy,
    upsert_current_street,
)
from zupa_vjernici.services.household_records import (
    household_as_legacy_record,
    household_field_defaults_from_legacy,
    sync_household_nested_records,
    upsert_current_household,
    visit_as_legacy_record,
    visit_field_defaults_from_legacy,
)
from financije.services.finance_records import (
    cashbook_as_legacy_record,
    cashbook_field_defaults_from_legacy,
    invoice_as_legacy_record,
    invoice_field_defaults_from_legacy,
    parish_debt_as_legacy_record,
    parish_debt_field_defaults_from_legacy,
)



# Kolekcije koje više ne smiju ostati u Parish.data nakon cutovera.
ORM_BACKED_COLLECTION_KEYS = frozenset({
    'streets',
    'families',
    'visits',
    'parishioners',  # derived — never persist
    'tasks',
    'events',
    'publicSubmissions',
    'announcements',
    'pastoralCouncil',
    'economicCouncil',
    'parishDecree',
    'docBindings',
    'parishDebts',
    'invoices',
    'cashbook',
    'luknoDefaultAmount',
    'intentions',
    'massSchedule',
    'massExceptions',
    'zupniListicIssues',
})


def _record_identifier(record: dict, fallback_prefix: str, index: int) -> str:
    record_id = str(record.get('id') or '').strip()
    if record_id:
        return record_id
    return f'{fallback_prefix}-{index + 1}'


def _payloads_from_queryset(queryset) -> list[dict]:
    return [copy.deepcopy(row.payload or {}) for row in queryset]


@with_tenant_schema
def _replace_list_collection(model, parish: Parish, records: list, *, id_prefix: str):
    records = list(records or [])
    keep_identifiers = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            continue
        public_identifier = _record_identifier(record, id_prefix, index)
        payload = copy.deepcopy(record)
        payload.setdefault('id', public_identifier)
        keep_identifiers.add(public_identifier)
        model.objects.update_or_create(
            parish=parish,
            public_identifier=public_identifier,
            defaults={'payload': payload},
        )
    removed = model.objects.filter(parish=parish).exclude(
        public_identifier__in=keep_identifiers,
    )
    if model._meta.label_lower == 'ured.parishcalendarevent':
        for public_identifier in removed.values_list('public_identifier', flat=True):
            release_resources(
                source_model=model._meta.label_lower,
                source_id=public_identifier,
            )
    removed.delete()


@with_tenant_schema
def _replace_typed_collection(
        model,
        parish: Parish,
        records: list,
        *,
        id_prefix: str,
        defaults_from_legacy,
) -> None:
    keep_identifiers = set()
    for index, record in enumerate(records or []):
        if not isinstance(record, dict):
            continue
        public_identifier = _record_identifier(record, id_prefix, index)
        payload = copy.deepcopy(record)
        payload.setdefault('id', public_identifier)
        keep_identifiers.add(public_identifier)
        defaults = defaults_from_legacy(payload)
        instance = model.objects.filter(
            parish=parish,
            public_identifier=public_identifier,
        ).first()
        scheduling_changed = _scheduling_values_changed(instance, defaults)
        if model._meta.label_lower == 'ured.publicsubmission':
            from ured.services.public_submission_commands import (
                save_public_submission,
            )

            if instance is None:
                instance = model(
                    parish=parish,
                    public_identifier=public_identifier,
                    **defaults,
                )
            else:
                for field_name, field_value in defaults.items():
                    setattr(instance, field_name, field_value)
            save_public_submission(
                instance,
                source='operational_store_compatibility',
            )
        elif instance is None:
            instance = model(
                parish=parish,
                public_identifier=public_identifier,
                **defaults,
            )
            instance.save()
        else:
            _save_with_workflow_status(instance, defaults)
        if scheduling_changed:
            _sync_typed_schedule(instance)
    removed = model.objects.filter(parish=parish).exclude(
        public_identifier__in=keep_identifiers,
    )
    if model._meta.label_lower == 'ured.publicsubmission':
        return
    if model._meta.label_lower == 'ured.parishcalendarevent':
        for public_identifier in removed.values_list('public_identifier', flat=True):
            release_resources(
                source_model=model._meta.label_lower,
                source_id=public_identifier,
            )
    removed.delete()


_SCHEDULING_FIELD_NAMES = {
    'ured.parishcalendarevent': (
        'event_date', 'event_time', 'end_time', 'place', 'owner',
    ),
    'zupa_vjernici.pastoralvisit': (
        'scheduled_on', 'scheduled_time', 'duration_minutes', 'address', 'priest',
    ),
}


def _scheduling_values_changed(instance, defaults: dict) -> bool:
    if instance is None:
        return True
    field_names = _SCHEDULING_FIELD_NAMES.get(instance._meta.label_lower, ())
    return any(
        getattr(instance, field_name) != defaults.get(field_name)
        for field_name in field_names
    )


def _sync_typed_schedule(instance) -> None:
    label = instance._meta.label_lower
    if label != 'ured.parishcalendarevent':
        return
    if instance.event_date is None:
        release_resources(source_model=label, source_id=instance.public_identifier)
        return
    reserve_calendar_event(
        event_id=instance.public_identifier,
        title=instance.title,
        event_date=instance.event_date,
        event_time=instance.event_time,
        end_time=instance.end_time,
        place=instance.place,
        owner=instance.owner,
        confirm_warnings=True,
    )


def _replace_uuid_model_collection(
    model,
    records: list,
    *,
    defaults_from_legacy,
    skip_defaults=None,
) -> None:
    """Upsert po UUID ``id`` pa obriši redove kojih više nema u listi."""
    keep_pks = set()
    for record in records or []:
        if not isinstance(record, dict):
            continue
        defaults = defaults_from_legacy(record)
        if skip_defaults and skip_defaults(defaults):
            continue
        pk = parse_optional_uuid(record.get('id'))
        instance = model.objects.filter(pk=pk).first() if pk else None
        if instance is None:
            instance = model(**defaults)
            instance.save()
        else:
            _save_with_workflow_status(instance, defaults)
        keep_pks.add(instance.pk)
    model.objects.exclude(pk__in=keep_pks).delete()


def _save_with_workflow_status(instance, defaults: dict) -> None:
    """Kompatibilni dict upsert ne smije zaobići deklarirani prijelaz."""
    definition = workflow_definition(instance)
    values = dict(defaults)
    desired_status = None
    if definition and definition.status_field in values:
        desired_status = values.pop(definition.status_field)
    for field_name, field_value in values.items():
        setattr(instance, field_name, field_value)
    instance.save()
    if definition is None or desired_status == getattr(
        instance, definition.status_field
    ):
        return
    current_status = str(getattr(instance, definition.status_field))
    transition_rule = next((
        rule for rule in definition.transitions
        if not rule.internal_only
        and current_status in rule.sources
        and rule.target == desired_status
    ), None)
    if transition_rule is None:
        raise ValidationError(
            f'Nema dopuštenog prijelaza iz „{current_status}” u „{desired_status}”.'
        )
    perform_transition(
        instance,
        transition_rule.action,
        metadata={'source': 'operational_store_compatibility'},
    )


# key → (model, defaults_from_legacy, optional skip_defaults)
_LITURGICAL_SAVERS = {
    'intentions': (MassIntention, mass_intention_field_defaults_from_legacy, None),
    'massSchedule': (
        MassScheduleSlot,
        mass_schedule_slot_field_defaults_from_legacy,
        None,
    ),
    'massExceptions': (
        MassException,
        mass_exception_field_defaults_from_legacy,
        None,
    ),
    'zupniListicIssues': (
        BulletinIssue,
        bulletin_issue_field_defaults_from_legacy,
        lambda defaults: (
            defaults['week_start'] is None or defaults['week_end'] is None
        ),
    ),
}


def _mass_schedule_candidates(records: list) -> list[dict]:
    candidates = []
    for index, record in enumerate(records or []):
        if not isinstance(record, dict):
            continue
        defaults = mass_schedule_slot_field_defaults_from_legacy(record)
        candidates.append({
            'id': str(record.get('id') or f'__new_{index}'),
            'day': defaults['day_label'],
            'time': defaults['mass_time'],
            'durationMinutes': defaults['duration_minutes'],
            'weekdays': defaults['weekdays'],
            'location': defaults['location'],
            'validFrom': (
                defaults['valid_from'].isoformat() if defaults['valid_from'] else ''
            ),
            'validUntil': (
                defaults['valid_until'].isoformat() if defaults['valid_until'] else ''
            ),
            'noMass': defaults['no_mass'],
        })
    return candidates


def _mass_schedule_signature(records: list) -> tuple:
    return tuple(sorted(
        (
            candidate['id'],
            candidate['time'],
            candidate['durationMinutes'],
            tuple(sorted(candidate['weekdays'])),
            candidate['location'].casefold().strip(),
            candidate['validFrom'],
            candidate['validUntil'],
            candidate['noMass'],
        )
        for candidate in _mass_schedule_candidates(records)
    ))


def _validate_mass_schedule_collection(records: list) -> None:
    candidates = _mass_schedule_candidates(records)
    hard_conflicts = []
    for candidate in candidates:
        conflicts = recurring_mass_conflicts(candidate, candidates)
        conflicts.extend(reservation_conflicts_for_recurring_mass(candidate))
        hard_conflicts.extend(
            conflict for conflict in conflicts if conflict['level'] == 'hard'
        )
    if hard_conflicts:
        raise ValidationError({
            'massSchedule': (
                'Raspored misa sadrži preklapanje zauzete lokacije.'
            ),
        })


@with_tenant_schema
def _save_liturgical_collections(parish: Parish, parish_data: dict) -> None:
    proposed_mass_schedule = list(parish_data.get('massSchedule') or [])
    current_mass_schedule = [
        mass_schedule_slot_as_legacy_record(slot)
        for slot in MassScheduleSlot.objects.all()
    ]
    if _mass_schedule_signature(proposed_mass_schedule) != _mass_schedule_signature(
        current_mass_schedule
    ):
        _validate_mass_schedule_collection(proposed_mass_schedule)
    for key, (model, defaults_fn, skip_fn) in _LITURGICAL_SAVERS.items():
        _replace_uuid_model_collection(
            model,
            parish_data.get(key),
            defaults_from_legacy=defaults_fn,
            skip_defaults=skip_fn,
        )


@with_tenant_schema
def save_liturgical_collections(parish: Parish, parish_data: dict) -> None:
    """Spremi sve liturgijske ORM kolekcije iz parish dicta (puni save)."""
    with transaction.atomic():
        _save_liturgical_collections(parish, parish_data)
        parish.save(update_fields=['updated_at'])


@with_tenant_schema
def _save_financial_collections(parish: Parish, parish_data: dict) -> None:
    _replace_typed_collection(
        ParishDebt,
        parish,
        parish_data.get('parishDebts'),
        id_prefix='pd',
        defaults_from_legacy=parish_debt_field_defaults_from_legacy,
    )
    _replace_typed_collection(
        Invoice,
        parish,
        parish_data.get('invoices'),
        id_prefix='inv',
        defaults_from_legacy=invoice_field_defaults_from_legacy,
    )
    _replace_typed_collection(
        CashbookEntry,
        parish,
        parish_data.get('cashbook'),
        id_prefix='cb',
        defaults_from_legacy=cashbook_field_defaults_from_legacy,
    )

    lukno_raw = parish_data.get('luknoDefaultAmount', 0)
    try:
        lukno_amount = Decimal(str(lukno_raw or 0))
    except (InvalidOperation, TypeError, ValueError):
        lukno_amount = Decimal('0')
    FinanceSettings.objects.update_or_create(
        parish=parish,
        defaults={'lukno_default_amount': lukno_amount},
    )


@with_tenant_schema
def save_financial_collections(parish: Parish, parish_data: dict) -> None:
    """Spremi samo ORM kolekcije koje mijenjaju financijske stranice."""
    with transaction.atomic():
        _save_financial_collections(parish, parish_data)
        parish.save(update_fields=['updated_at'])


def _load_parish_community_collections(parish: Parish) -> dict:
    families = [
        household_as_legacy_record(household)
        for household in Household.current.filter(parish=parish)
        .prefetch_related(
            Prefetch(
                'memberships',
                queryset=HouseholdMembership.current.select_related(
                    'person',
                ).order_by('sort_order', 'historical_name'),
            ),
            'contributions',
        )
        .order_by('surname', 'public_identifier')
    ]
    parishioners = []
    for family in families:
        for family_member in family.get('members') or []:
            parishioners.append({
                'id': family_member.get('id'),
                'family': family.get('surname', ''),
                'name': family_member.get('name', ''),
                'phone': family.get('phone', ''),
                'email': family.get('email', ''),
                'status': (
                    'aktivan'
                    if family.get('status') == 'aktivna'
                    else family.get('status', '')
                ),
                'roles': family_member.get('roles') or [],
            })
    return {
        'streets': [
            street_as_legacy_record(street)
            for street in Street.current.filter(parish=parish).order_by(
                'sort_order',
                'name',
            )
        ],
        'families': families,
        'visits': [
            visit_as_legacy_record(visit)
            for visit in PastoralVisit.objects.filter(parish=parish).order_by(
                'scheduled_on',
                'public_identifier',
            )
        ],
        'parishioners': parishioners,
    }


def _load_office_collections(parish: Parish) -> dict:
    office_data = {
        'tasks': [
            office_task_as_legacy_record(task)
            for task in OfficeTask.objects.filter(parish=parish)
        ],
        'events': [
            calendar_event_as_legacy_record(event)
            for event in ParishCalendarEvent.objects.filter(parish=parish)
        ],
        'publicSubmissions': [
            public_submission_as_legacy_record(submission)
            for submission in PublicSubmission.objects.filter(parish=parish)
        ],
        'announcements': [
            announcement_as_legacy_record(announcement)
            for announcement in Announcement.objects.filter(parish=parish)
        ],
        'docBindings': _payloads_from_queryset(
            DocumentBinding.objects.filter(parish=parish)
        ),
        'pastoralCouncil': {},
        'economicCouncil': {},
    }
    councils = Council.objects.filter(parish=parish).prefetch_related(
        Prefetch(
            'memberships',
            queryset=CouncilMembership.current.select_related('person'),
        ),
    )
    for council in councils:
        payload = council_as_legacy_record(council)
        if council.council_type == Council.CouncilType.PASTORAL:
            office_data['pastoralCouncil'] = payload
        elif council.council_type == Council.CouncilType.ECONOMIC:
            office_data['economicCouncil'] = payload
    founding_decree = ParishFoundingDecree.objects.filter(
        parish=parish
    ).first()
    office_data['parishDecree'] = decree_as_legacy_record(founding_decree)
    return office_data


def _load_financial_collections(parish: Parish) -> dict:
    finance_settings = FinanceSettings.objects.filter(parish=parish).first()
    return {
        'parishDebts': [
            parish_debt_as_legacy_record(debt)
            for debt in ParishDebt.objects.filter(parish=parish)
        ],
        'invoices': [
            invoice_as_legacy_record(invoice)
            for invoice in Invoice.objects.filter(parish=parish)
        ],
        'cashbook': [
            cashbook_as_legacy_record(entry)
            for entry in CashbookEntry.objects.filter(parish=parish)
        ],
        'luknoDefaultAmount': float(
            finance_settings.lukno_default_amount
            if finance_settings is not None
            else 0
        ),
    }


def _load_liturgical_collections() -> dict:
    return {
        'intentions': [
            mass_intention_as_legacy_record(intention)
            for intention in MassIntention.objects.all()
        ],
        'massSchedule': [
            mass_schedule_slot_as_legacy_record(slot)
            for slot in MassScheduleSlot.objects.all()
        ],
        'massExceptions': [
            mass_exception_as_legacy_record(exception)
            for exception in MassException.objects.all()
        ],
        'zupniListicIssues': [
            bulletin_issue_as_legacy_record(issue)
            for issue in BulletinIssue.objects.all()
        ],
    }


@with_tenant_schema
def load_operational_collections(parish: Parish) -> dict:
    """Sastavi legacy parish_data dict isključivo iz ORM-a."""
    return {
        **_load_parish_community_collections(parish),
        **_load_office_collections(parish),
        **_load_financial_collections(parish),
        **_load_liturgical_collections(),
    }


def _save_streets(parish: Parish, parish_data: dict) -> dict[str, Street]:
    keep_streets = set()
    for index, record in enumerate(parish_data.get('streets') or []):
        if not isinstance(record, dict):
            continue
        public_identifier = _record_identifier(record, 'st', index)
        payload = copy.deepcopy(record)
        payload.setdefault('id', public_identifier)
        keep_streets.add(public_identifier)
        upsert_current_street(
            parish,
            public_identifier,
            street_field_defaults_from_legacy(payload),
        )
    close_current_scd2_rows(
        Street.objects.filter(parish=parish).exclude(
            public_identifier__in=keep_streets,
        ),
    )
    return {
        street.public_identifier: street
        for street in Street.current.filter(parish=parish)
    }


def _save_households(
    parish: Parish,
    parish_data: dict,
    street_by_public_id: dict[str, Street],
) -> dict[str, Household]:
    keep_families = set()
    for index, record in enumerate(parish_data.get('families') or []):
        if not isinstance(record, dict):
            continue
        public_identifier = _record_identifier(record, 'f', index)
        payload = copy.deepcopy(record)
        payload.setdefault('id', public_identifier)
        keep_families.add(public_identifier)
        street_public_identifier = str(payload.get('streetId') or '')
        household, _created = upsert_current_household(
            parish,
            public_identifier,
            household_field_defaults_from_legacy(
                payload,
                street=street_by_public_id.get(street_public_identifier),
            ),
        )
        sync_household_nested_records(household, payload)

    households_to_close = Household.current.filter(parish=parish).exclude(
        public_identifier__in=keep_families,
    )
    for household in list(households_to_close):
        sync_household_nested_records(
            household,
            {
                'members': [],
                'relatives': [],
                'husband': None,
                'wife': None,
                'contributions': [],
            },
        )
    close_current_scd2_rows(households_to_close)
    return {
        household.public_identifier: household
        for household in Household.current.filter(parish=parish)
    }


def _save_visits(
    parish: Parish,
    parish_data: dict,
    household_by_public_id: dict[str, Household],
) -> None:
    keep_visits = set()
    for index, record in enumerate(parish_data.get('visits') or []):
        if not isinstance(record, dict):
            continue
        public_identifier = _record_identifier(record, 'v', index)
        payload = copy.deepcopy(record)
        payload.setdefault('id', public_identifier)
        keep_visits.add(public_identifier)
        family_public_identifier = str(payload.get('familyId') or '')
        existing_visit = PastoralVisit.objects.filter(
            parish=parish,
            public_identifier=public_identifier,
        ).first()
        defaults = visit_field_defaults_from_legacy(
            payload,
            household=household_by_public_id.get(family_public_identifier),
        )
        scheduling_changed = _scheduling_values_changed(existing_visit, defaults)
        visit, _created = PastoralVisit.objects.update_or_create(
            parish=parish,
            public_identifier=public_identifier,
            defaults=defaults,
        )
        if scheduling_changed:
            if visit.scheduled_on is None:
                release_resources(
                    source_model='zupa_vjernici.pastoralvisit',
                    source_id=public_identifier,
                )
            else:
                reserve_pastoral_visit(
                    visit_id=public_identifier,
                    title=visit.person_name,
                    scheduled_on=visit.scheduled_on,
                    scheduled_time=visit.scheduled_time,
                    duration_minutes=visit.duration_minutes,
                    address=visit.address,
                    priest=visit.priest,
                    confirm_warnings=True,
                )
    removed_visits = PastoralVisit.objects.filter(parish=parish).exclude(
        public_identifier__in=keep_visits,
    )
    for public_identifier in removed_visits.values_list('public_identifier', flat=True):
        release_resources(
            source_model='zupa_vjernici.pastoralvisit',
            source_id=public_identifier,
        )
    removed_visits.delete()


def _save_office_collections(parish: Parish, parish_data: dict) -> None:
    collection_savers = (
        (
            'tasks', OfficeTask, 't',
            office_task_field_defaults_from_legacy,
        ),
        (
            'events', ParishCalendarEvent, 'e',
            calendar_event_field_defaults_from_legacy,
        ),
        (
            'publicSubmissions', PublicSubmission, 'ps',
            public_submission_field_defaults_from_legacy,
        ),
        (
            'announcements', Announcement, 'ann',
            announcement_field_defaults_from_legacy,
        ),
    )
    for data_key, model, id_prefix, defaults_from_legacy in collection_savers:
        _replace_typed_collection(
            model,
            parish,
            parish_data.get(data_key),
            id_prefix=id_prefix,
            defaults_from_legacy=defaults_from_legacy,
        )
    _replace_list_collection(
        DocumentBinding,
        parish,
        parish_data.get('docBindings'),
        id_prefix='db',
    )
    sync_council_from_legacy(
        parish,
        Council.CouncilType.PASTORAL,
        parish_data.get('pastoralCouncil'),
    )
    sync_council_from_legacy(
        parish,
        Council.CouncilType.ECONOMIC,
        parish_data.get('economicCouncil'),
    )
    sync_founding_decree_from_legacy(
        parish,
        parish_data.get('parishDecree'),
    )


@with_tenant_schema
def save_operational_collections(parish: Parish, parish_data: dict) -> None:
    """Upsert svih ORM-backed kolekcija iz legacy dicta."""
    with transaction.atomic():
        street_by_public_id = _save_streets(parish, parish_data)
        household_by_public_id = _save_households(
            parish,
            parish_data,
            street_by_public_id,
        )
        _save_visits(parish, parish_data, household_by_public_id)
        _save_office_collections(parish, parish_data)
        _save_financial_collections(parish, parish_data)
        _save_liturgical_collections(parish, parish_data)


def strip_orm_backed_keys(parish_data: dict) -> dict:
    """Vrati kopiju bez kolekcija koje žive u ORM-u (Parish.data ostaje prazan)."""
    cleaned = copy.deepcopy(parish_data)
    for key in ORM_BACKED_COLLECTION_KEYS:
        cleaned.pop(key, None)
    # Already-cutover sacrament/registry keys also stripped by caller
    return cleaned
