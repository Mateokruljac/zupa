"""Analitika nadzorne ploče — statistika (iz analytics-engine.js)."""
from __future__ import annotations

from datetime import date

from pastoral.services.dates import month_key
from financije.ledgers import PARISH_BALANCE_LEDGER, entry_ledger
from financije.services.debts import collect_debts, cat_meta


def _recent_month_starts(
    number_of_months: int,
    *,
    today: date | None = None,
) -> list[date]:
    current_date = today or date.today()
    current_month_index = current_date.year * 12 + current_date.month - 1
    month_starts = []
    for offset in range(number_of_months - 1, -1, -1):
        year, zero_based_month = divmod(current_month_index - offset, 12)
        month_starts.append(date(year, zero_based_month + 1, 1))
    return month_starts


def compute_cashbook_months(data: dict, months: int = 6) -> list[dict]:
    rows = []
    for month_start in _recent_month_starts(months):
        month_prefix = month_key(month_start)
        entries = [
            entry
            for entry in data.get('cashbook') or []
            if (entry.get('date') or '').startswith(month_prefix)
            and entry_ledger(entry) == PARISH_BALANCE_LEDGER
        ]
        rows.append({
            'label': month_start.strftime('%b'),
            'in': sum(float(e.get('amount') or 0) for e in entries if e.get('type') == 'ulaz'),
            'out': sum(float(e.get('amount') or 0) for e in entries if e.get('type') == 'izlaz'),
        })
    return rows


def compute_debt_categories(data: dict) -> list[dict]:
    rows = collect_debts(data, only_unpaid=True)
    counts: dict[str, int] = {}
    for r in rows:
        cat = r.get('category') or 'ostalo'
        counts[cat] = counts.get(cat, 0) + 1
    return [
        {'id': cid, 'label': cat_meta(cid, 'receivable').get('label', cid), 'count': n}
        for cid, n in counts.items()
    ]


def compute_stats(data: dict) -> dict:
    today = date.today()
    mk = month_key(today)
    intentions = data.get('intentions') or []
    intentions_month = [n for n in intentions if (n.get('date') or '').startswith(mk)]
    paid_month = sum(1 for n in intentions_month if n.get('paid'))
    stipend_sum = sum(float(n.get('stipend') or 0) for n in intentions_month)
    year = today.year
    conf = next((c for c in data.get('confirmations') or [] if c.get('year') == year), None)
    if not conf and data.get('confirmations'):
        conf = data['confirmations'][0]

    recent_intention_counts = []
    for month_start in _recent_month_starts(6, today=today):
        month_prefix = month_key(month_start)
        recent_intention_counts.append({
            'label': month_start.strftime('%b'),
            'count': sum(
                1
                for intention in intentions
                if (intention.get('date') or '').startswith(month_prefix)
            ),
        })

    lukno_paid = lukno_unpaid = 0
    donation_year = 0.0
    for fam in data.get('families') or []:
        for row in fam.get('contributions') or []:
            if row.get('year') != year:
                continue
            category = (row.get('category') or 'lukno').strip() or 'lukno'
            if category == 'lukno':
                if row.get('luknoPaid'):
                    lukno_paid += 1
                else:
                    lukno_unpaid += 1
            if category == 'obiteljski_dar':
                donation_year += float(row.get('luknoAmount') or 0)
            donation_year += float(row.get('churchDonation') or 0)

    return {
        'intentionsMonth': len(intentions_month),
        'paidPct': round(paid_month / len(intentions_month) * 100) if intentions_month else 0,
        'stipendSum': stipend_sum,
        'sacramentCounts': {
            'krštenja': len(data.get('baptisms') or []),
            'vjenčanja': len(data.get('weddings') or []),
            'pogrebi': len(data.get('funerals') or []),
            'krizmanici': len((conf or {}).get('candidates') or []),
        },
        'last6': recent_intention_counts,
        'luknoPaid': lukno_paid,
        'luknoUnpaid': lukno_unpaid,
        'donationYear': donation_year,
        'cashbookMonths': compute_cashbook_months(data),
        'debtCategories': compute_debt_categories(data),
    }
