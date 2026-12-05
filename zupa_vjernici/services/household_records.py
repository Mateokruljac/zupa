"""
Kućanstvo, članstvo i posjete ↔ camelCase dict stranice Obitelji.

Član kartona nije `HouseholdMember`. Identitet je `Person`; pripadnost je
`HouseholdMembership` (SCD2). Sakramenti se čitaju iz događaja, ne iz JSON-a.

`husband` / `wife` u dictu su projekcija članstava s `spouse_side`, ne stupci
kućanstva. Relatives su ista tablica s `lives_in_household=False`.
"""
from __future__ import annotations

from core.models import OPEN_ENDED_VALID_TO, close_current_scd2_rows, upsert_current_scd2
from core.utils import (
    _decimal_amount as decimal_amount,
    _iso_or_empty as iso_or_empty,
    _parse_iso_date as parse_iso_date,
    _parse_iso_time as parse_iso_time,
)
from sakramenti.models import EventParticipant, SacramentalEvent
from sakramenti.services.family_card_sacraments import (
    sacrament_labels_by_person_id,
    sync_family_card_sacraments,
)
from django_multitenant.schema import with_tenant_schema
from zupa_vjernici.models import (
    Household,
    HouseholdContribution,
    HouseholdMembership,
    PastoralVisit,
)
from zupa_vjernici.services.person_identity import (
    birth_year_as_text,
    find_or_create_person,
    split_person_name,
)


def _string_or_empty(value) -> str:
    if value is None:
        return ''
    return str(value)


def _display_name(membership: HouseholdMembership) -> str:
    if membership.person_id:
        return str(membership.person)
    return membership.historical_name or ''


def _birth_year_value(membership: HouseholdMembership):
    raw = membership.recorded_birth_year
    if not raw and membership.person_id and membership.person.date_of_birth:
        raw = str(membership.person.date_of_birth.year)
    if raw.isdigit():
        return int(raw)
    return raw


def _member_name_parts(membership: HouseholdMembership) -> tuple[str, str]:
    if membership.person_id:
        return (
            membership.person.given_names or '',
            membership.person.surname or '',
        )
    return split_person_name(membership.historical_name)


def _member_birth_date(membership: HouseholdMembership) -> str:
    if membership.person_id and membership.person.date_of_birth:
        return membership.person.date_of_birth.isoformat()
    return ''


def membership_as_member_record(membership: HouseholdMembership, sacraments) -> dict:
    given_name, surname = _member_name_parts(membership)
    return {
        'id': membership.public_identifier,
        'name': _display_name(membership),
        'givenName': given_name,
        'surname': surname,
        'birthYear': _birth_year_value(membership),
        'birthDate': _member_birth_date(membership),
        'relation': membership.role or '',
        'sacraments': list(sacraments or []),
        'roles': list(membership.pastoral_roles or []),
        'notes': membership.notes or '',
    }


def membership_as_relative_record(membership: HouseholdMembership) -> dict:
    return {
        'id': membership.public_identifier,
        'name': _display_name(membership),
        'relation': membership.role or '',
        'birthYear': membership.recorded_birth_year or '',
        'notes': membership.notes or '',
    }


@with_tenant_schema
def _event_field_for_person(person, event_type: str, field_name: str) -> str:
    if person is None:
        return ''
    participant = (
        EventParticipant.objects.filter(
            person=person,
            role=EventParticipant.Role.RECIPIENT,
            event__event_type=event_type,
        )
        .exclude(event__status=SacramentalEvent.Status.CANCELLED)
        .select_related('event')
        .first()
    )
    if not participant:
        return ''
    event = participant.event
    if field_name == 'date':
        return iso_or_empty(event.event_date)
    if field_name == 'place':
        return event.place_name or ''
    return ''


def spouse_as_legacy_record(membership: HouseholdMembership | None) -> dict | None:
    if membership is None:
        return None
    person = membership.person if membership.person_id else None
    birth_year = membership.recorded_birth_year
    if not birth_year and person and person.date_of_birth:
        birth_year = str(person.date_of_birth.year)
    return {
        'name': _display_name(membership),
        'birthYear': birth_year,
        'birthPlace': (person.place_of_birth if person else '') or '',
        'baptismDate': _event_field_for_person(
            person, SacramentalEvent.EventType.BAPTISM, 'date',
        ),
        'baptismPlace': _event_field_for_person(
            person, SacramentalEvent.EventType.BAPTISM, 'place',
        ),
        'weddingChurch': _event_field_for_person(
            person, SacramentalEvent.EventType.MARRIAGE, 'place',
        ),
        'notes': membership.notes or '',
    }


def contribution_as_legacy_record(contribution: HouseholdContribution) -> dict:
    from zupa_vjernici.services.contribution_categories import (
        contribution_category_label,
        normalize_contribution_category,
    )

    category = normalize_contribution_category(contribution.category)
    return {
        'id': contribution.public_identifier,
        'year': contribution.year,
        'category': category,
        'categoryLabel': contribution_category_label(category),
        'luknoPaid': bool(contribution.lukno_paid),
        'luknoAmount': float(contribution.lukno_amount or 0),
        'luknoPaidAt': iso_or_empty(contribution.lukno_paid_at),
        'churchDonation': float(contribution.church_donation or 0),
        'donationDate': iso_or_empty(contribution.donation_date),
        'notes': contribution.notes or '',
    }


def household_as_legacy_record(household: Household) -> dict:
    """Sastavlja UI karton obitelji samo iz otvorenih članstava.

    Zatvorene SCD2 verzije članstva namjerno se ne prikazuju.
    """
    memberships = [
        membership
        for membership in household.memberships.all()
        if membership.date_to == OPEN_ENDED_VALID_TO
    ]
    person_ids = [
        membership.person_id
        for membership in memberships
        if membership.person_id
    ]
    sacraments_by_person = sacrament_labels_by_person_id(person_ids)
    residents = [
        membership
        for membership in memberships
        if membership.lives_in_household
    ]
    relatives = [
        membership
        for membership in memberships
        if not membership.lives_in_household
    ]
    husband = next(
        (
            membership
            for membership in residents
            if membership.spouse_side == HouseholdMembership.SpouseSide.HUSBAND
        ),
        None,
    )
    wife = next(
        (
            membership
            for membership in residents
            if membership.spouse_side == HouseholdMembership.SpouseSide.WIFE
        ),
        None,
    )
    return {
        'id': household.public_identifier,
        'surname': household.surname or '',
        'streetId': household.street_public_identifier or '',
        'address': household.address or '',
        'phone': household.phone or '',
        'email': household.email or '',
        'status': household.status or 'aktivna',
        'preferredMass': household.preferred_mass or '',
        'pastoralNotes': household.pastoral_notes or '',
        'originPlace': household.origin_place or '',
        'lastVisit': iso_or_empty(household.last_visit_on),
        'tags': list(household.tags or []),
        'husband': spouse_as_legacy_record(husband),
        'wife': spouse_as_legacy_record(wife),
        'members': [
            membership_as_member_record(
                membership,
                sacraments_by_person.get(membership.person_id, []),
            )
            for membership in residents
            if not membership.public_identifier.startswith('spouse-')
        ],
        'contributions': [
            contribution_as_legacy_record(contribution)
            for contribution in household.contributions.all()
        ],
        'relatives': [
            membership_as_relative_record(membership)
            for membership in relatives
        ],
    }


def household_field_defaults_from_legacy(record: dict, street=None) -> dict:
    return {
        'surname': str(record.get('surname') or ''),
        'street': street,
        'street_public_identifier': str(record.get('streetId') or ''),
        'address': str(record.get('address') or ''),
        'phone': str(record.get('phone') or ''),
        'email': str(record.get('email') or ''),
        'status': str(record.get('status') or 'aktivna'),
        'preferred_mass': str(record.get('preferredMass') or ''),
        'pastoral_notes': str(record.get('pastoralNotes') or ''),
        'origin_place': str(record.get('originPlace') or ''),
        'last_visit_on': parse_iso_date(record.get('lastVisit')),
        'tags': list(record.get('tags') or [])
        if isinstance(record.get('tags'), list)
        else [],
        'payload': {},
    }


@with_tenant_schema
def upsert_current_household(parish, public_identifier: str, defaults: dict):
    """Verzira kućanstvo i preusmjeri djecu na novi otvoreni red.

    Članstva, lukno i posjete FK-om drže `household_id` (record_id).
    Ako `save_new` zatvori stari red, bez ovog preusmjeravanja ostala bi
    siročad na zatvorenoj verziji i karton bi izgledao prazan.
    """
    previous = Household.current.filter(
        parish=parish,
        public_identifier=public_identifier,
    ).first()
    previous_pk = previous.pk if previous else None
    household, created = upsert_current_scd2(
        Household,
        {'parish': parish, 'public_identifier': public_identifier},
        defaults,
    )
    if previous_pk and household.pk != previous_pk:
        HouseholdMembership.objects.filter(household_id=previous_pk).update(
            household=household,
        )
        HouseholdContribution.objects.filter(household_id=previous_pk).update(
            household=household,
        )
        PastoralVisit.objects.filter(household_id=previous_pk).update(
            household=household,
        )
    return household, created


def _upsert_membership(
    household: Household,
    *,
    public_identifier: str,
    full_name: str,
    relation: str,
    birth_year,
    birth_date: str = '',
    notes: str,
    sort_order: int,
    lives_in_household: bool,
    pastoral_roles=None,
    spouse_side: str = '',
    place_of_birth: str = '',
    sacrament_labels=None,
    is_head: bool = False,
) -> HouseholdMembership:
    """Otvara ili ažurira trenutačno članstvo i veže ga na Person.

    `relation` ostaje slobodni tekst kartona (majka, sin…). `spouse_side`
    označava bračni karton. Sakramenti se sinkroniziraju samo ako je lista
    poslana — inače se stubovi ne diraju.
    """
    person = find_or_create_person(
        household.parish,
        full_name=full_name,
        fallback_surname=household.surname,
        relation=relation or spouse_side,
        birth_year=birth_year_as_text(birth_year),
        birth_date=birth_date,
        place_of_birth=place_of_birth,
    )
    membership, _created = upsert_current_scd2(
        HouseholdMembership,
        {
            'household': household,
            'public_identifier': public_identifier,
        },
        {
            'person': person,
            'historical_name': str(full_name or ''),
            'role': str(relation or ''),
            'spouse_side': spouse_side or '',
            'lives_in_household': lives_in_household,
            'is_head': is_head,
            'recorded_birth_year': birth_year_as_text(birth_year),
            'pastoral_roles': list(pastoral_roles or [])
            if isinstance(pastoral_roles, list)
            else [],
            'notes': str(notes or ''),
            'sort_order': sort_order,
        },
    )
    if sacrament_labels is not None:
        sync_family_card_sacraments(person, household.parish, sacrament_labels)
    return membership


def _matching_spouse_membership(
    household: Household,
    full_name: str,
) -> HouseholdMembership | None:
    normalized_name = full_name.casefold()
    memberships = HouseholdMembership.current.filter(
        household=household,
    ).select_related('person')
    for membership in memberships:
        display_name = _display_name(membership).casefold()
        first_display_name = display_name.split()[0] if display_name else ''
        if normalized_name in {display_name, first_display_name}:
            return membership
        if membership.person_id:
            given_names = membership.person.given_names.casefold()
            if normalized_name == given_names or normalized_name.startswith(
                given_names
            ):
                return membership
    return None


def _spouse_sacrament_labels(spouse_record: dict) -> list[str] | None:
    sacrament_labels = []
    if spouse_record.get('baptismDate'):
        sacrament_labels.append('krštenje')
    if spouse_record.get('weddingChurch') or spouse_record.get('weddingCivil'):
        sacrament_labels.append('vjenčanje')
    return sacrament_labels or None


def _update_spouse_sacramental_events(
    household: Household,
    membership: HouseholdMembership,
    spouse_record: dict,
) -> None:
    person = membership.person
    if not person:
        return
    from sakramenti.services.family_card_sacraments import (
        family_card_public_identifier,
    )

    def family_card_event(event_type: str):
        return SacramentalEvent.objects.filter(
            parish=household.parish,
            event_type=event_type,
            public_identifier=family_card_public_identifier(
                person.pk,
                event_type,
            ),
        ).first()

    if spouse_record.get('baptismDate'):
        baptism_event = family_card_event(
            SacramentalEvent.EventType.BAPTISM
        )
        if baptism_event:
            baptism_event.event_date = parse_iso_date(
                spouse_record.get('baptismDate')
            )
            baptism_event.place_name = str(
                spouse_record.get('baptismPlace') or ''
            )[:200]
            baptism_event.save(
                update_fields=['event_date', 'place_name', 'updated_at']
            )

    wedding_place = (
        spouse_record.get('weddingChurch')
        or spouse_record.get('weddingCivil')
    )
    if wedding_place:
        marriage_event = family_card_event(
            SacramentalEvent.EventType.MARRIAGE
        )
        if marriage_event:
            marriage_event.place_name = str(wedding_place)[:200]
            marriage_event.save(
                update_fields=['place_name', 'updated_at']
            )


@with_tenant_schema
def _apply_spouse_record(
    household: Household,
    spouse_record,
    spouse_side: str,
    keep_identifiers: set,
) -> None:
    if not isinstance(spouse_record, dict):
        return
    full_name = str(spouse_record.get('name') or '').strip()
    if not full_name:
        return
    matching = _matching_spouse_membership(household, full_name)
    public_identifier = (
        matching.public_identifier if matching else f'spouse-{spouse_side}'
    )
    keep_identifiers.add(public_identifier)
    relation = matching.role if matching else (
        'muž' if spouse_side == HouseholdMembership.SpouseSide.HUSBAND else 'žena'
    )
    membership = _upsert_membership(
        household,
        public_identifier=public_identifier,
        full_name=full_name,
        relation=relation,
        birth_year=spouse_record.get('birthYear'),
        notes=str(spouse_record.get('notes') or ''),
        sort_order=matching.sort_order if matching else 0,
        lives_in_household=True,
        pastoral_roles=matching.pastoral_roles if matching else [],
        spouse_side=spouse_side,
        place_of_birth=str(spouse_record.get('birthPlace') or ''),
        sacrament_labels=_spouse_sacrament_labels(spouse_record),
        is_head=spouse_side == HouseholdMembership.SpouseSide.HUSBAND,
    )
    _update_spouse_sacramental_events(household, membership, spouse_record)


def _list_records(record: dict, field_name: str) -> list:
    records = record.get(field_name)
    return records if isinstance(records, list) else []


def _sync_household_members(household: Household, record: dict) -> set[str]:
    keep_identifiers = set()
    for index, member_record in enumerate(_list_records(record, 'members')):
        if not isinstance(member_record, dict):
            continue
        public_identifier = str(
            member_record.get('id')
            or f'm-{household.public_identifier}-{index + 1}'
        )
        keep_identifiers.add(public_identifier)
        _upsert_membership(
            household,
            public_identifier=public_identifier,
            full_name=str(member_record.get('name') or ''),
            relation=str(member_record.get('relation') or ''),
            birth_year=member_record.get('birthYear'),
            birth_date=str(member_record.get('birthDate') or ''),
            notes=str(member_record.get('notes') or ''),
            sort_order=index,
            lives_in_household=True,
            pastoral_roles=(
                member_record.get('roles')
                if isinstance(member_record.get('roles'), list)
                else []
            ),
            sacrament_labels=(
                member_record.get('sacraments')
                if isinstance(member_record.get('sacraments'), list)
                else []
            ),
        )
    return keep_identifiers


def _sync_household_relatives(
    household: Household,
    record: dict,
) -> set[str]:
    keep_identifiers = set()
    for index, relative_record in enumerate(
        _list_records(record, 'relatives')
    ):
        if not isinstance(relative_record, dict):
            continue
        public_identifier = str(
            relative_record.get('id')
            or f'rel-{household.public_identifier}-{index + 1}'
        )
        keep_identifiers.add(public_identifier)
        _upsert_membership(
            household,
            public_identifier=public_identifier,
            full_name=str(relative_record.get('name') or ''),
            relation=str(relative_record.get('relation') or ''),
            birth_year=relative_record.get('birthYear'),
            notes=str(relative_record.get('notes') or ''),
            sort_order=1000 + index,
            lives_in_household=False,
        )
    return keep_identifiers


def _contribution_defaults(contribution_record: dict) -> dict:
    year_raw = contribution_record.get('year')
    try:
        year_value = int(year_raw) if year_raw not in (None, '') else 0
    except (TypeError, ValueError):
        year_value = 0
    category = str(
        contribution_record.get('category')
        or HouseholdContribution.CATEGORY_LUKNO
    )
    if category not in dict(HouseholdContribution.CATEGORY_CHOICES):
        category = HouseholdContribution.CATEGORY_LUKNO
    return {
        'year': year_value,
        'category': category,
        'lukno_paid': bool(contribution_record.get('luknoPaid')),
        'lukno_amount': decimal_amount(
            contribution_record.get('luknoAmount')
        ),
        'lukno_paid_at': parse_iso_date(
            contribution_record.get('luknoPaidAt')
        ),
        'church_donation': decimal_amount(
            contribution_record.get('churchDonation')
        ),
        'donation_date': parse_iso_date(
            contribution_record.get('donationDate')
        ),
        'notes': str(contribution_record.get('notes') or ''),
    }


def _sync_household_contributions(household: Household, record: dict) -> None:
    keep_identifiers = set()
    for index, contribution_record in enumerate(
        _list_records(record, 'contributions')
    ):
        if not isinstance(contribution_record, dict):
            continue
        public_identifier = str(
            contribution_record.get('id')
            or f'yc-{household.public_identifier}-{index + 1}'
        )
        keep_identifiers.add(public_identifier)
        HouseholdContribution.objects.update_or_create(
            household=household,
            public_identifier=public_identifier,
            defaults=_contribution_defaults(contribution_record),
        )
    household.contributions.exclude(
        public_identifier__in=keep_identifiers,
    ).delete()


@with_tenant_schema
def sync_household_nested_records(household: Household, record: dict) -> None:
    """Sinkronizira članove, rodbinu, bračni karton i lukno s UI dictom.

    Članstva kojih više nema u dictu se zatvaraju (SCD2), ne brišu.
    Lukno ostaje FCTA i i dalje se briše ako nestane iz kartona.
    """
    keep_identifiers = _sync_household_members(household, record)
    keep_identifiers.update(_sync_household_relatives(household, record))

    _apply_spouse_record(
        household,
        record.get('husband'),
        HouseholdMembership.SpouseSide.HUSBAND,
        keep_identifiers,
    )
    _apply_spouse_record(
        household,
        record.get('wife'),
        HouseholdMembership.SpouseSide.WIFE,
        keep_identifiers,
    )

    close_current_scd2_rows(
        household.memberships.exclude(public_identifier__in=keep_identifiers),
    )
    _sync_household_contributions(household, record)


def visit_as_legacy_record(visit: PastoralVisit) -> dict:
    return {
        'id': visit.public_identifier,
        'scheduled': iso_or_empty(visit.scheduled_on),
        'scheduledTime': visit.scheduled_time.strftime('%H:%M') if visit.scheduled_time else '',
        'durationMinutes': visit.duration_minutes,
        'type': visit.visit_type or '',
        'person': visit.person_name or '',
        'familyId': visit.family_public_identifier or '',
        'address': visit.address or '',
        'priest': visit.priest or '',
        'purpose': visit.purpose or '',
        'done': bool(visit.is_done),
        'report': visit.report or '',
    }


def visit_field_defaults_from_legacy(record: dict, household=None) -> dict:
    return {
        'household': household,
        'family_public_identifier': str(record.get('familyId') or ''),
        'scheduled_on': parse_iso_date(record.get('scheduled')),
        'scheduled_time': parse_iso_time(record.get('scheduledTime')),
        'duration_minutes': max(1, int(record.get('durationMinutes') or 60)),
        'is_done': bool(record.get('done')),
        'visit_type': str(record.get('type') or ''),
        'person_name': str(record.get('person') or ''),
        'address': str(record.get('address') or ''),
        'priest': str(record.get('priest') or ''),
        'purpose': str(record.get('purpose') or ''),
        'report': str(record.get('report') or ''),
        'payload': {},
    }
