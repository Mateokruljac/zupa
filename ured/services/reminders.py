"""Podsjetnici — agregacija obaveza župnog ureda (iz reminders-engine.js)."""
from __future__ import annotations

from datetime import date

from pastoral.services.dates import add_days_iso, days_since, today_iso


PRIORITY_ORDER = {'visoka': 0, 'srednja': 1, 'niska': 2}


def _append_public_submission_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for submission in data.get('publicSubmissions') or []:
        if submission.get('status') != 'nova':
            continue
        reminders.append({
            'id': f"sub_{submission.get('id')}",
            'priority': 'visoka',
            'category': 'prijava',
            'title': (
                'Nova javna prijava: '
                f"{submission.get('formType') or submission.get('type', 'obrazac')}"
            ),
            'sub': submission.get('submittedAt', ''),
            'href': f"javne-prijave?submission={submission.get('id', '')}",
            'due': today,
        })


def _append_task_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for task in data.get('tasks') or []:
        if task.get('done'):
            continue
        due_date = task.get('due') or ''
        is_late = due_date and due_date < today
        reminders.append({
            'id': f"task_{task.get('id')}",
            'priority': (
                'visoka'
                if is_late or task.get('priority') == 'visoka'
                else 'srednja'
            ),
            'category': 'zadatak',
            'title': task.get('title', 'Zadatak'),
            'sub': f"{task.get('category', '')} · rok {due_date or '—'}",
            'href': f"kalendar?view=tasks&task={task.get('id', '')}",
            'due': due_date or today,
        })


def _append_intention_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for intention in data.get('intentions') or []:
        if intention.get('paid') or float(intention.get('stipend') or 0) <= 0:
            continue
        intention_date = intention.get('date') or ''
        reminders.append({
            'id': f"nak_{intention.get('id')}",
            'priority': 'visoka' if intention_date <= today else 'srednja',
            'category': 'nakana',
            'title': f"Neplaćena nakana: {intention.get('intentionFor', '')}",
            'sub': f"{intention_date} {intention.get('massTime', '')}",
            'href': f"nakane?date={intention_date}",
            'due': intention_date,
        })


def _append_family_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
    current_year: int,
) -> None:
    for family in data.get('families') or []:
        current_lukno = next(
            (
                contribution
                for contribution in family.get('contributions') or []
                if contribution.get('year') == current_year
                and (
                    (contribution.get('category') or 'lukno').strip()
                    or 'lukno'
                ) == 'lukno'
            ),
            None,
        )
        if current_lukno and not current_lukno.get('luknoPaid'):
            reminders.append({
                'id': f"lukno_{family.get('id')}_{current_year}",
                'priority': 'srednja',
                'category': 'lukno',
                'title': (
                    f"Lukno {current_year} — obitelj {family.get('surname', '')}"
                ),
                'sub': family.get('address') or family.get('phone') or '',
                'href': f"obitelji#family={family.get('id', '')}",
                'due': today,
            })

        if family.get('status') != 'aktivna':
            continue
        notes = (family.get('pastoralNotes') or '').lower()
        days_from_last_visit = days_since(family.get('lastVisit'))
        if 'posjetiti' not in notes and days_from_last_visit <= 60:
            continue
        reminders.append({
            'id': f"visit_fam_{family.get('id')}",
            'priority': 'visoka' if days_from_last_visit > 120 else 'srednja',
            'category': 'posjet',
            'title': f"Posjet obitelji {family.get('surname', '')}",
            'sub': (
                f"Zadnja posjeta: {family.get('lastVisit')}"
                if family.get('lastVisit')
                else 'Još nema zabilježenog posjeta'
            ),
            'href': f"obitelji#family={family.get('id', '')}",
            'due': today,
        })


def _append_visit_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for visit in data.get('visits') or []:
        scheduled_date = visit.get('scheduled')
        if visit.get('done') or not scheduled_date:
            continue
        if scheduled_date > add_days_iso(7):
            continue
        reminders.append({
            'id': f"visit_{visit.get('id')}",
            'priority': 'visoka' if scheduled_date < today else 'srednja',
            'category': 'posjet',
            'title': visit.get('purpose') or 'Pastoralni posjet',
            'sub': (
                f"{visit.get('person') or visit.get('familyLabel') or ''}"
                f" · {scheduled_date}"
            ),
            'href': 'posjete',
            'due': scheduled_date,
        })


def _append_upcoming_sacrament_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    sacrament_configurations = (
        ('baptisms', 'krsenja', 'Krštenje', 'baptismDate', 'childName'),
        ('weddings', 'vjencanja', 'Vjenčanje', 'weddingDate', 'couple'),
    )
    for collection_name, page, label, date_key, name_key in sacrament_configurations:
        for record in data.get(collection_name) or []:
            sacrament_date = record.get(date_key) or ''
            if (
                not sacrament_date
                or sacrament_date < today
                or sacrament_date > add_days_iso(14)
            ):
                continue
            reminders.append({
                'id': f"sac_{collection_name}_{record.get('id')}",
                'priority': 'srednja',
                'category': 'sakrament',
                'title': f"{label}: {record.get(name_key, '')}",
                'sub': sacrament_date,
                'href': page,
                'due': sacrament_date,
            })


def _append_funeral_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for funeral in data.get('funerals') or []:
        funeral_date = funeral.get('funeralDate') or ''
        if not funeral_date or not today <= funeral_date <= add_days_iso(7):
            continue
        reminders.append({
            'id': f"fun_{funeral.get('id')}",
            'priority': 'visoka',
            'category': 'pogreb',
            'title': f"Pogreb: {funeral.get('deceased', '')}",
            'sub': funeral_date,
            'href': 'pogrebi',
            'due': funeral_date,
        })


def _append_invoice_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for invoice in data.get('invoices') or []:
        if invoice.get('direction') == 'outgoing':
            continue
        if invoice.get('status') in ('placen', 'storno'):
            continue
        outstanding_amount = (
            float(invoice.get('total') or 0)
            - float(invoice.get('paidAmount') or 0)
        )
        if outstanding_amount <= 0:
            continue
        supplier = (
            invoice.get('supplierName')
            or invoice.get('payerName')
            or 'dobavljač'
        )
        due_date = invoice.get('dueDate') or today
        reminders.append({
            'id': f"inv_{invoice.get('id')}",
            'priority': (
                'visoka'
                if invoice.get('dueDate') and invoice['dueDate'] < today
                else 'srednja'
            ),
            'category': 'racun',
            'title': f"Ulazni račun {invoice.get('number', '')} — {supplier}",
            'sub': f'{outstanding_amount:.2f} € za platiti',
            'href': 'racuni',
            'due': due_date,
        })


def _append_debt_reminders(
    reminders: list[dict],
    data: dict,
    today: str,
) -> None:
    for debt in data.get('parishDebts') or []:
        if debt.get('paid') or float(debt.get('amount') or 0) <= 0:
            continue
        reminders.append({
            'id': f"debt_{debt.get('id')}",
            'priority': (
                'visoka'
                if (debt.get('dueDate') or '9999') < today
                else 'srednja'
            ),
            'category': 'dug',
            'title': debt.get('label', 'Dugovanje'),
            'sub': debt.get('dueDate', ''),
            'href': 'dugovanja',
            'due': debt.get('dueDate') or today,
        })


def collect_reminders(data: dict, *, include_dismissed: bool = False) -> list[dict]:
    """Vrati podsjetnike sortirane po prioritetu i datumu dospijeća.

    ``include_dismissed`` ostaje dio kompatibilnog ugovora. Dismiss stanje živi
    u klijentskom ``localStorage`` pa ga poslužitelj nema čime filtrirati.
    """
    today = today_iso()
    current_year = date.today().year
    reminders: list[dict] = []

    _append_public_submission_reminders(reminders, data, today)
    _append_task_reminders(reminders, data, today)
    _append_intention_reminders(reminders, data, today)
    _append_family_reminders(reminders, data, today, current_year)
    _append_visit_reminders(reminders, data, today)
    _append_upcoming_sacrament_reminders(reminders, data, today)
    _append_funeral_reminders(reminders, data, today)
    _append_invoice_reminders(reminders, data, today)
    _append_debt_reminders(reminders, data, today)

    reminders.sort(
        key=lambda reminder: (
            PRIORITY_ORDER.get(reminder['priority'], 9),
            reminder.get('due') or '',
        )
    )
    return reminders
