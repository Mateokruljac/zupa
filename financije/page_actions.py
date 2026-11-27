"""
POST akcije HTML stranica financija.

`pastoral.page_actions.dispatcher` zove `handle_finance_action` za svaki
POST. Ako akcija pripada financijama, vraća True (dispatcher ne traži
dalje). Validacija je na Django formama; mutacija dicta na
`api_actions` / `debt_mutations`; persist na `ParishDataService`.

Lukno i stipend nisu `save_financial` — žive u obiteljima i sakramentima,
zato `_save_debt_change` bira `save` umjesto samo financijskog spremanja.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from django.contrib import messages

from django_multitenant.schema import with_tenant_schema

from financije.ledgers import (
    LEDGER_CRKVENI,
    LEDGER_GRADNJA,
    LEDGER_KOLEKTE,
    ledger_label,
    normalize_ledger,
)
from financije.api_actions import (
    create_cashbook_entry,
    mark_invoice_paid,
    upsert_invoice,
)
from financije.forms import (
    CashbookEntryForm,
    DonationForm,
    InvoiceForm,
    ParishDebtForm,
)
from financije.services.debt_mutations import (
    add_parish_debt,
    mark_debt_paid,
    parse_debt_source,
)
from pastoral.services.api_action_handlers.shared import normalize_parish_data

if TYPE_CHECKING:
    from pastoral.services.data import ParishDataService


@with_tenant_schema
def _save_debt_change(
    parish_data_service: ParishDataService,
    parish_data: dict,
    debt_source: dict | None,
) -> None:
    """
    Sprema parish dict nakon oznake plaćanja.

    Ručni `parishDebts` idu kroz `save_financial`. Potraživanje s
    obitelji, nakane ili sakramenta mora proći puni `save`, inače se
    `luknoPaid` / `stipendPaid` izgubi.
    """
    if debt_source and debt_source.get('type') == 'parishDebts':
        parish_data_service.save_financial(parish_data)
    else:
        parish_data_service.save(parish_data)


def _mark_debt_paid_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    debt_source = parse_debt_source(request.POST.get('source', ''))
    if mark_debt_paid(parish_data, debt_source):
        _save_debt_change(
            parish_data_service,
            parish_data,
            debt_source,
        )
        messages.success(request, 'Označeno kao plaćeno.')
    else:
        messages.error(request, 'Stavka nije pronađena.')


def _add_parish_debt_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    parish_debt_form = ParishDebtForm(request.POST)
    if parish_debt_form.is_valid():
        add_parish_debt(
            parish_data,
            {**parish_debt_form.cleaned_data, 'direction': 'payable'},
        )
        parish_data_service.save_financial(parish_data)
        messages.success(request, 'Dugovanje dodano.')
    else:
        messages.error(request, 'Provjerite unos.')


def _add_cashbook_entry_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    cashbook_entry_form = CashbookEntryForm(request.POST)
    if not cashbook_entry_form.is_valid():
        messages.error(request, 'Provjerite unos.')
        return

    cleaned_data = cashbook_entry_form.cleaned_data
    normalize_parish_data(parish_data)
    create_cashbook_entry(parish_data, {
        'fields': {
            'date': cleaned_data['date'].isoformat(),
            'type': cleaned_data['entry_type'],
            'ledger': normalize_ledger(
                cleaned_data['ledger'],
                cleaned_data['category'],
            ),
            'category': cleaned_data['category'],
            'description': cleaned_data['description'],
            'amount': float(cleaned_data['amount']),
            'paymentMethod': (
                cleaned_data.get('payment_method') or 'gotovina'
            ),
        },
    })
    parish_data_service.save_financial(parish_data)
    messages.success(request, 'Unos u blagajnu dodan.')


def _add_donation_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    donation_form = DonationForm(request.POST)
    if not donation_form.is_valid():
        messages.error(request, 'Provjerite unos donacije.')
        return

    cleaned_data = donation_form.cleaned_data
    purpose = cleaned_data['purpose']
    if purpose not in {LEDGER_CRKVENI, LEDGER_GRADNJA, LEDGER_KOLEKTE}:
        purpose = LEDGER_CRKVENI
    description_parts = ['Donacija']
    donor = (cleaned_data.get('donor') or '').strip()
    note = (cleaned_data.get('note') or '').strip()
    if donor:
        description_parts.append(donor)
    if note:
        description_parts.append(note)

    normalize_parish_data(parish_data)
    create_cashbook_entry(parish_data, {
        'fields': {
            'date': cleaned_data['date'].isoformat(),
            'type': 'ulaz',
            'ledger': normalize_ledger(purpose, 'donacija'),
            'category': 'donacija',
            'description': ' — '.join(description_parts),
            'amount': float(cleaned_data['amount']),
            'paymentMethod': (
                cleaned_data.get('payment_method') or 'gotovina'
            ),
        },
    })
    parish_data_service.save_financial(parish_data)
    messages.success(
        request,
        f'Donacija upisana u {ledger_label(purpose)}.',
    )


def _add_invoice_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    invoice_form = InvoiceForm(request.POST)
    if not invoice_form.is_valid():
        messages.error(request, 'Provjerite unos računa.')
        return

    cleaned_data = invoice_form.cleaned_data
    invoice_amount = float(cleaned_data['amount'])
    issue_date = cleaned_data.get('issue_date')
    due_date = cleaned_data.get('due_date')
    normalize_parish_data(parish_data)
    upsert_invoice(parish_data, {
        'fields': {
            'number': cleaned_data['number'],
            'issueDate': issue_date.isoformat() if issue_date else '',
            'dueDate': due_date.isoformat() if due_date else '',
            'supplierName': cleaned_data['supplier_name'],
            'category': cleaned_data['category'],
            'description': cleaned_data['description'],
            'amount': invoice_amount,
            'vatRate': 0,
            'total': invoice_amount,
            'status': 'primljen',
            'paidAmount': 0,
            'direction': 'incoming',
        },
    })
    parish_data_service.save_financial(parish_data)
    messages.success(request, 'Račun dodan.')


def _mark_invoice_paid_action(
    request,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> None:
    normalize_parish_data(parish_data)
    operation_result = mark_invoice_paid(
        parish_data,
        {'id': request.POST.get('invoice_id', '')},
    )
    if operation_result.get('ok'):
        parish_data_service.save_financial(parish_data)
        messages.success(request, 'Račun označen kao plaćen.')
    else:
        messages.error(request, 'Račun nije pronađen.')


def handle_finance_action(
    request,
    page_slug: str,
    action_name: str,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> bool:
    """Usmjeri financijski POST prema jednoj kohezivnoj akciji."""
    if action_name == 'mark_debt_paid':
        _mark_debt_paid_action(request, parish_data, parish_data_service)
        return True

    action_handlers = {
        ('dugovanja', 'add_parish_debt'): _add_parish_debt_action,
        ('blagajna', 'add_cashbook_entry'): _add_cashbook_entry_action,
        ('blagajna', 'add_donation'): _add_donation_action,
        ('racuni', 'add_invoice'): _add_invoice_action,
        ('racuni', 'mark_invoice_paid'): _mark_invoice_paid_action,
    }
    action_handler = action_handlers.get((page_slug, action_name))
    if action_handler is None:
        return False
    action_handler(request, parish_data, parish_data_service)
    return True
