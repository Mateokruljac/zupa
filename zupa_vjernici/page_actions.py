"""POST akcije za obitelji, ulice i pastoralne posjete."""
from __future__ import annotations

from typing import TYPE_CHECKING
import uuid

from django.contrib import messages

from core.scheduling import SchedulingConflict, release_resources
from pastoral.services.api_action_handlers.shared import normalize_parish_data
from pastoral.services.resource_availability import reserve_pastoral_visit
from zupa_vjernici.api_actions import (
    create_family,
    delete_street,
    delete_visit,
    toggle_visit_done,
    update_family,
    update_family_notes,
    upsert_contribution,
    upsert_family_member,
    upsert_street,
    upsert_visit,
)
from django_multitenant.schema import with_tenant_schema
from zupa_vjernici.forms import (
    FamilyContributionForm,
    FamilyForm,
    FamilyMemberForm,
    FamilyNotesForm,
    StreetForm,
    VisitForm,
)

if TYPE_CHECKING:
    from pastoral.services.data import ParishDataService


def _save_family_member_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    family_member_form = FamilyMemberForm(request.POST)
    if family_member_form.is_valid():
        cleaned_member = family_member_form.cleaned_data
        birth_date = cleaned_member.get('birth_date')
        action_result = upsert_family_member(parish_data, {
            'family_id': request.POST.get('family_id', ''),
            'member_id': request.POST.get('member_id', ''),
            'given_name': cleaned_member.get('given_name') or '',
            'surname': cleaned_member.get('surname') or '',
            'relation': cleaned_member.get('relation') or '',
            'birth_date': birth_date.isoformat() if birth_date else '',
            'notes': cleaned_member.get('notes') or '',
        })
        if action_result.get('ok'):
            parish_data_service.save(parish_data)
            messages.success(
                request,
                'Član obitelji je spremljen.'
                if request.POST.get('member_id')
                else 'Član obitelji je dodan.',
            )
        else:
            messages.error(
                request,
                'Član obitelji nije mogao biti spremljen.',
            )
    else:
        messages.error(request, 'Provjerite podatke člana obitelji.')


def _save_family_contribution_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    contribution_form = FamilyContributionForm(request.POST)
    if contribution_form.is_valid():
        cleaned_data = contribution_form.cleaned_data
        paid_at = cleaned_data.get('paid_at')
        action_result = upsert_contribution(parish_data, {
            'family_id': request.POST.get('family_id', ''),
            'contribution_id': cleaned_data.get('contribution_id') or '',
            'year': cleaned_data['year'],
            'category': cleaned_data['category'],
            'amount': cleaned_data['amount'],
            'paid_at': paid_at.isoformat() if paid_at else '',
            'notes': cleaned_data.get('notes') or '',
        })
        if action_result.get('ok'):
            parish_data_service.save(parish_data)
            messages.success(request, 'Lukno i darovi su spremljeni.')
        else:
            messages.error(
                request,
                'Financijski zapis nije mogao biti spremljen.',
            )
    else:
        messages.error(request, 'Provjerite podatke lukna i darova.')


def _update_family_notes_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    notes_form = FamilyNotesForm(request.POST)
    if notes_form.is_valid():
        action_result = update_family_notes(parish_data, {
            'family_id': request.POST.get('family_id', ''),
            'pastoral_notes': (
                notes_form.cleaned_data.get('pastoral_notes') or ''
            ),
        })
        if action_result.get('ok'):
            parish_data_service.save(parish_data)
            messages.success(request, 'Bilješka je spremljena.')
        else:
            messages.error(request, 'Bilješka nije mogla biti spremljena.')
    else:
        messages.error(request, 'Provjerite tekst bilješke.')


def _street_response(street: dict) -> dict:
    return {
        'id': street.get('id'),
        'name': street.get('name') or '',
        'city': street.get('city') or '',
    }


def _add_street_from_family_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    street_form = StreetForm(request.POST)
    if not street_form.is_valid():
        request.pastoral_json_response = {
            'ok': False,
            'error': 'invalid_street',
        }
        return

    cleaned_street = street_form.cleaned_data
    street_name = cleaned_street['name'].strip()
    existing_street = next(
        (
            street
            for street in parish_data.get('streets', [])
            if (street.get('name') or '').strip().casefold()
            == street_name.casefold()
        ),
        None,
    )
    if existing_street:
        request.pastoral_json_response = {
            'ok': True,
            'street': _street_response(existing_street),
        }
        return

    normalize_parish_data(parish_data)
    operation_result = upsert_street(parish_data, {
        'name': street_name,
        'city': cleaned_street.get('city') or '',
        'notes': cleaned_street.get('notes') or '',
    })
    if not operation_result.get('ok'):
        request.pastoral_json_response = {
            'ok': False,
            'error': 'street_not_saved',
        }
        return

    parish_data_service.save(parish_data)
    request.pastoral_json_response = {
        'ok': True,
        'street': _street_response(operation_result['item']),
    }


def _save_family_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
    action_name: str,
) -> None:
    family_form = FamilyForm(
        request.POST,
        streets=parish_data.get('streets', []),
    )
    if not family_form.is_valid():
        messages.error(request, 'Provjerite osnovne podatke obitelji.')
        return

    cleaned_data = family_form.cleaned_data
    if action_name == 'add_family':
        action_result = create_family(parish_data, cleaned_data)
    else:
        update_payload = {
            'id': request.POST.get('family_id', ''),
            **cleaned_data,
        }
        if 'pastoral_notes' not in request.POST:
            update_payload.pop('pastoral_notes', None)
        action_result = update_family(parish_data, update_payload)

    if action_result.get('ok'):
        parish_data_service.save(parish_data)
        success_message = (
            'Karton obitelji je dodan.'
            if action_name == 'add_family'
            else 'Podaci obitelji su spremljeni.'
        )
        messages.success(request, success_message)
    else:
        messages.error(
            request,
            'Karton obitelji nije mogao biti spremljen.',
        )


@with_tenant_schema
def handle_family_action(
    request,
    page_slug: str,
    action_name: str,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> bool:
    if page_slug != 'obitelji':
        return False

    if action_name in {'add_family', 'update_family'}:
        _save_family_action(
            request,
            parish_data,
            parish_data_service,
            action_name,
        )
        return True

    action_handlers = {
        'save_family_member': _save_family_member_action,
        'save_family_contribution': _save_family_contribution_action,
        'update_family_notes': _update_family_notes_action,
        'add_street': _add_street_from_family_action,
    }
    action_handler = action_handlers.get(action_name)
    if action_handler is None:
        return False
    action_handler(request, parish_data, parish_data_service)
    return True


def _upsert_street_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    street_form = StreetForm(request.POST)
    if not street_form.is_valid():
        messages.error(request, 'Provjerite unos ulice.')
        return

    cleaned_data = street_form.cleaned_data
    street_payload = {
        'id': request.POST.get('street_id') or None,
        'name': cleaned_data['name'],
        'city': cleaned_data.get('city') or '',
        'notes': cleaned_data.get('notes') or '',
    }
    normalize_parish_data(parish_data)
    operation_result = upsert_street(parish_data, street_payload)
    if operation_result.get('ok'):
        parish_data_service.save(parish_data)
        messages.success(request, 'Ulica spremljena.')
    else:
        messages.error(request, 'Provjerite unos ulice.')


def _delete_street_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    normalize_parish_data(parish_data)
    operation_result = delete_street(
        parish_data,
        {'id': request.POST.get('street_id', '')},
    )
    if operation_result.get('ok'):
        parish_data_service.save(parish_data)
        messages.success(request, 'Ulica obrisana.')
    elif operation_result.get('error') == 'has_families':
        count = operation_result.get('family_count') or 0
        messages.error(
            request,
            (
                f'Ulicu nije moguće obrisati dok na njoj postoji '
                f'{count} povezanih obitelji. Premjestite ili odspojite '
                f'obitelji pa pokušajte ponovno.'
            ),
        )
    else:
        messages.error(request, 'Ulica nije obrisana.')


def _upsert_visit_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    visit_form = VisitForm(request.POST)
    if not visit_form.is_valid():
        messages.error(request, 'Provjerite unos posjeta.')
        return

    cleaned_data = visit_form.cleaned_data
    visit_payload = {
        'scheduled': cleaned_data['scheduled'].isoformat(),
        'scheduledTime': (
            cleaned_data['scheduled_time'].strftime('%H:%M')
            if cleaned_data.get('scheduled_time') else ''
        ),
        'durationMinutes': cleaned_data.get('duration_minutes') or 60,
        'person': cleaned_data['person'],
        'type': cleaned_data['visit_type'],
        'address': cleaned_data.get('address') or '',
        'priest': cleaned_data.get('priest') or '',
        'familyId': cleaned_data.get('family_id') or '',
        'report': cleaned_data.get('report') or '',
    }
    visit_id = request.POST.get('visit_id') or f"v_{uuid.uuid4().hex[:8]}"
    try:
        conflicts = reserve_pastoral_visit(
            visit_id=visit_id,
            title=cleaned_data['person'],
            scheduled_on=cleaned_data['scheduled'],
            scheduled_time=cleaned_data.get('scheduled_time'),
            duration_minutes=cleaned_data.get('duration_minutes') or 60,
            address=cleaned_data.get('address') or '',
            priest=cleaned_data.get('priest') or '',
            actor=request.user,
            confirm_warnings=cleaned_data.get('confirm_conflicts', False),
        )
    except SchedulingConflict as error:
        if error.confirmation_required:
            messages.warning(
                request,
                'Svećenik ima drugi termin. Označite potvrdu preklopa i spremite ponovno.',
            )
        else:
            messages.error(request, 'Svećenik nije dostupan u odabranom terminu.')
        return
    operation_result = upsert_visit(
        parish_data,
        {
            'id': visit_id,
            'fields': visit_payload,
            'create': not bool(request.POST.get('visit_id')),
        },
    )
    if operation_result.get('ok'):
        parish_data_service.save(parish_data)
        if conflicts:
            messages.info(request, 'Posjet je spremljen uz evidentirani dopušteni preklop.')
        messages.success(request, 'Posjet spremljen.')
    else:
        messages.error(request, 'Posjet nije spremljen.')


def _toggle_visit_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    visit_id = request.POST.get('visit_id', '')
    operation_result = toggle_visit_done(parish_data, {'id': visit_id})
    if operation_result.get('ok'):
        parish_data_service.save(parish_data)
        messages.success(request, 'Status posjeta ažuriran.')


def _delete_visit_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    visit_id = request.POST.get('visit_id', '')
    release_resources(
        source_model='zupa_vjernici.pastoralvisit',
        source_id=visit_id,
    )
    operation_result = delete_visit(
        parish_data,
        {'id': visit_id},
    )
    if operation_result.get('ok'):
        parish_data_service.save(parish_data)
        messages.success(request, 'Posjet obrisan.')
    else:
        messages.error(request, 'Posjet nije obrisan.')


@with_tenant_schema
def handle_streets_and_visits_action(
    request,
    page_slug: str,
    action_name: str,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> bool:
    action_handlers = {
        ('ulice', 'upsert_street'): _upsert_street_action,
        ('ulice', 'delete_street'): _delete_street_action,
        ('posjete', 'upsert_visit'): _upsert_visit_action,
        ('posjete', 'toggle_visit'): _toggle_visit_action,
        ('posjete', 'delete_visit'): _delete_visit_action,
    }
    action_handler = action_handlers.get((page_slug, action_name))
    if action_handler is None:
        return False
    action_handler(request, parish_data, parish_data_service)
    return True


def handle_parish_community_action(
    request,
    page_slug: str,
    action_name: str,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> bool:
    if handle_family_action(
        request,
        page_slug,
        action_name,
        parish_data,
        parish_data_service,
    ):
        return True
    return handle_streets_and_visits_action(
        request,
        page_slug,
        action_name,
        parish_data,
        parish_data_service,
    )
