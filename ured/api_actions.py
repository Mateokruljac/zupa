"""API mutacije za zadatke i javne prijave župnog ureda."""
from __future__ import annotations

from datetime import date

from sakramenti.api_actions import upsert_sacrament
from sakramenti.forms_public import (
    compose_baptism_child_name,
    compose_baptism_godparents_line,
    compose_baptism_parents_line,
    compose_couple_name,
    compose_person_name,
    compose_school_class,
    compose_sponsor_name,
    compose_wedding_witnesses_line,
    pastoral_year_end,
)
from sakramenti.services.api_action_handlers.formation import (
    upsert_confirmation_candidate,
    upsert_first_communion_candidate,
)


PUBLIC_SUBMISSION_TYPE_ALIASES = {
    'prijava-krizma': 'krizma',
    'prijava-krsenje': 'krstenje',
    'prijava-pricest': 'pricest',
    'prijava-ukop': 'ukop',
    'prijava-vjencanje': 'vjencanje',
}


def toggle_task(data: dict, action_payload: dict) -> dict:
    task_record = next(
        (
            task
            for task in data.get('tasks', [])
            if task.get('id') == action_payload.get('id')
        ),
        None,
    )
    if not task_record:
        return {'ok': False, 'error': 'not_found'}
    task_record['done'] = not task_record.get('done')
    return {'ok': True, 'item': task_record}


def mark_public_submission_imported(data: dict, action_payload: dict) -> dict:
    submission = next(
        (
            public_submission
            for public_submission in data.get('publicSubmissions', [])
            if public_submission.get('id') == action_payload.get('id')
        ),
        None,
    )
    if not submission:
        return {'ok': False, 'error': 'not_found'}
    submission['status'] = 'preuzeto'
    return {'ok': True}


def _import_confirmation(data: dict, form_data: dict, year: int) -> None:
    upsert_confirmation_candidate(data, {
        'year': pastoral_year_end(form_data.get('pastoralna_godina')) or year,
        'name': compose_baptism_child_name(form_data) or '—',
        'birthDate': form_data.get('datum_rodjenja', ''),
        'school': form_data.get('skola', ''),
        'class': compose_school_class(form_data),
        'group': 'A',
        'baptized': form_data.get('datum_krstenja', ''),
        'sponsor': compose_sponsor_name(form_data),
        'status': 'upis',
        'oib': '',
    })


def _import_baptism(data: dict, form_data: dict, _year: int) -> None:
    upsert_sacrament(data, {
        'array_key': 'baptisms',
        'fields': {
            'childName': compose_baptism_child_name(form_data) or '—',
            'birthDate': form_data.get('datum_rodjenja', ''),
            'baptismDate': (
                form_data.get('dogovoreni_datum')
                or form_data.get('zeljeni_termin')
                or ''
            ),
            'parents': compose_baptism_parents_line(form_data),
            'godparents': compose_baptism_godparents_line(form_data),
            'celebrant': '',
            'registryNo': '',
            'status': 'upis',
        },
    })


def _first_communion_name(form_data: dict) -> tuple[str, str]:
    first_name = str(form_data.get('ime') or '').strip()
    last_name = str(form_data.get('prezime') or '').strip()
    if first_name or last_name:
        return first_name, last_name
    name_raw = str(form_data.get('ime_djeteta') or '—').strip()
    name_parts = name_raw.split()
    last_name = name_parts.pop() if len(name_parts) > 1 else ''
    first_name = ' '.join(name_parts) or name_raw
    return first_name, last_name


def _import_first_communion(data: dict, form_data: dict, year: int) -> None:
    first_name, last_name = _first_communion_name(form_data)
    upsert_first_communion_candidate(data, {
        'year': pastoral_year_end(form_data.get('pastoralna_godina')) or year,
        'fields': {
            'firstName': first_name,
            'lastName': last_name,
            'name': f'{first_name} {last_name}'.strip() or '—',
            'school': form_data.get('skola', ''),
            'class': compose_school_class(form_data),
            'parents': compose_baptism_parents_line(form_data),
            'paid': False,
        },
    })


def _import_wedding(data: dict, form_data: dict, _year: int) -> None:
    contact_phone = (
        form_data.get('telefon')
        or form_data.get('zarucnik_telefon')
        or form_data.get('zarucnica_telefon')
        or ''
    )
    upsert_sacrament(data, {
        'array_key': 'weddings',
        'fields': {
            'couple': compose_couple_name(form_data) or '—',
            'groomName': compose_person_name(
                form_data.get('zarucnik_ime'),
                form_data.get('zarucnik_prezime'),
            ),
            'brideName': compose_person_name(
                form_data.get('zarucnica_ime'),
                form_data.get('zarucnica_civilno_prezime')
                or form_data.get('zarucnica_rodjeno_prezime'),
            ),
            'weddingDate': form_data.get('dogovoreni_datum', ''),
            'church': form_data.get('zupa_vjencanja') or '',
            'contact': (
                f"{form_data.get('podnositelj') or ''} {contact_phone}"
            ).strip(),
            'celebrant': '',
            'preparatorySessions': 0,
            'documentsOk': False,
            'groomSponsor': compose_person_name(
                form_data.get('svjedok1_ime'),
                form_data.get('svjedok1_prezime'),
            ),
            'brideSponsor': compose_person_name(
                form_data.get('svjedok2_ime'),
                form_data.get('svjedok2_prezime'),
            ),
            'witnesses': compose_wedding_witnesses_line(form_data),
            'status': 'upis',
            'stipend': 0,
            'stipendPaid': False,
        },
    })


def _import_funeral(data: dict, form_data: dict, _year: int) -> None:
    desired_date = form_data.get('zeljeni_datum', '')
    upsert_sacrament(data, {
        'array_key': 'funerals',
        'fields': {
            'deceased': form_data.get('pokojnik') or '—',
            'deathDate': form_data.get('datum_smrti', ''),
            'funeralDate': desired_date,
            'cemetery': form_data.get('groblje', ''),
            'cemeteryLocation': form_data.get('groblje', ''),
            'celebrant': '',
            'massPlanned': False,
            'massDate': desired_date,
            'massTime': '',
            'familyContact': (
                f"{form_data.get('kontakt', '')} "
                f"{form_data.get('telefon', '')}"
            ).strip(),
            'status': 'upis',
            'stipend': 0,
            'stipendPaid': False,
        },
    })


PUBLIC_SUBMISSION_IMPORTERS = {
    'krizma': _import_confirmation,
    'krstenje': _import_baptism,
    'pricest': _import_first_communion,
    'vjencanje': _import_wedding,
    'ukop': _import_funeral,
}


def import_public_submission(data: dict, action_payload: dict) -> dict:
    submission = action_payload.get('submission') or action_payload
    raw_submission_type = submission.get('type') or submission.get('formType')
    submission_type = PUBLIC_SUBMISSION_TYPE_ALIASES.get(
        raw_submission_type,
        raw_submission_type,
    )
    importer = PUBLIC_SUBMISSION_IMPORTERS.get(submission_type)
    if importer is None:
        return {'ok': False, 'error': 'unknown_type'}

    form_data = submission.get('data') or {}
    year = int(action_payload.get('year') or date.today().year)
    importer(data, form_data, year)

    submission_id = submission.get('id')
    if submission_id:
        mark_public_submission_imported(data, {'id': submission_id})
    return {'ok': True}
