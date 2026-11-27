"""
Agregacija dugovanja za ekran i pregled — logika iz debts-engine.js.

Ne čuva vlastitu tablicu „svih dugova”. Sastavlja retke iz obiteljskog
lukna, misnih nakana, stipenda sakramenata, skupina pričesti/krizme i
ručnih `parishDebts`. Zato `mark_debt_paid` mora znati `source.type`.

`receivable` = tko duguje župi; `payable` = što župa duguje.
Pozivatelji: `debts_page_context`, `finance_reports_context`,
`pregled.services.analytics`, template tag `cat_meta`.
"""
from __future__ import annotations

from datetime import date

RECEIVABLE_CATEGORIES = [
    {'id': 'lukno', 'label': 'Lukno', 'color': '#5c2e3a'},
    {'id': 'nakane', 'label': 'Misne nakane', 'color': '#3d5a80'},
    {'id': 'krsenje', 'label': 'Krštenja', 'color': '#2d6a4f'},
    {'id': 'prva-pricest', 'label': 'Prva pričest', 'color': '#7c5c2e'},
    {'id': 'krizma', 'label': 'Krizma', 'color': '#6b4c9a'},
    {'id': 'vjencanje', 'label': 'Vjenčanja', 'color': '#9b2c5c'},
    {'id': 'pogreb', 'label': 'Pogrebi', 'color': '#4a4a4a'},
    {'id': 'ostalo', 'label': 'Ostalo', 'color': '#6d6760'},
]

PAYABLE_CATEGORIES = [
    {'id': 'režije', 'label': 'Režije', 'color': '#3d5a80'},
    {'id': 'dobavljaci', 'label': 'Dobavljači', 'color': '#b45309'},
    {'id': 'dz', 'label': 'Biskupija / DŽ', 'color': '#5c2e3a'},
    {'id': 'ostalo', 'label': 'Ostalo', 'color': '#6d6760'},
]


def _year_from_iso(iso: str | None) -> int:
    """Godina iz ISO datuma; neispravan ili kratak string pada na tekuću godinu."""
    if not iso or len(iso) < 4:
        return date.today().year
    try:
        return int(iso[:4])
    except ValueError:
        return date.today().year


def cat_meta(cat_id: str, direction: str) -> dict:
    """
    Boja i hrvatski naziv kategorije duga za predložak i pretragu.

    `payable` koristi `PAYABLE_CATEGORIES`, inače potraživanja.
    Nepoznat `cat_id` vraća sam id kao labelu, sivu boju — UI ne puca.

    Args:
        cat_id: Kod kategorije (`lukno`, `režije`, …).
        direction: `payable` ili `receivable`.

    Returns:
        Dict s `id`, `label`, `color`.
    """
    cats = PAYABLE_CATEGORIES if direction == 'payable' else RECEIVABLE_CATEGORIES
    for c in cats:
        if c['id'] == cat_id:
            return c
    return {'id': cat_id, 'label': cat_id, 'color': '#6d6760'}


def _is_visible_amount(amount: float, paid: bool, only_unpaid: bool) -> bool:
    return amount > 0 and (not only_unpaid or not paid)


def _family_receivables(data: dict, only_unpaid: bool) -> list[dict]:
    rows = []
    default_lukno_amount = data.get('luknoDefaultAmount', 150)
    for family in data.get('families', []):
        for contribution in family.get('contributions', []):
            category = (
                (contribution.get('category') or 'lukno').strip()
                or 'lukno'
            )
            if category != 'lukno':
                continue
            amount_value = contribution.get('luknoAmount')
            if amount_value in (None, ''):
                amount_value = default_lukno_amount
            amount = float(amount_value)
            paid = bool(contribution.get('luknoPaid'))
            if not _is_visible_amount(amount, paid, only_unpaid):
                continue
            rows.append({
                'id': f"lukno_{family['id']}_{contribution['year']}",
                'direction': 'receivable',
                'category': 'lukno',
                'year': int(contribution['year']),
                'amount': amount,
                'label': (
                    f"Lukno {contribution['year']} — "
                    f"{family.get('surname', '')}"
                ),
                'sublabel': family.get('address', ''),
                'contact': family.get('phone') or family.get('surname', ''),
                'dueDate': contribution.get('luknoPaidAt') or '',
                'paid': paid,
                'familyId': family.get('id'),
                'link_page': 'obitelji',
                'link_query': f"family={family.get('id', '')}",
                'source': {
                    'type': 'contribution',
                    'familyId': family.get('id'),
                    'year': contribution['year'],
                },
            })
    return rows


def _intention_receivables(data: dict, only_unpaid: bool) -> list[dict]:
    rows = []
    for intention in data.get('intentions', []):
        amount = float(intention.get('stipend') or 0)
        paid = bool(intention.get('paid'))
        if not _is_visible_amount(amount, paid, only_unpaid):
            continue
        intention_date = intention.get('date', '')
        rows.append({
            'id': f"nakana_{intention['id']}",
            'direction': 'receivable',
            'category': 'nakane',
            'year': _year_from_iso(intention_date),
            'amount': amount,
            'label': intention.get('intentionFor') or 'Nakana',
            'sublabel': (
                f"{intention_date} · misa {intention.get('massTime', '')}"
            ),
            'contact': '',
            'dueDate': intention_date,
            'paid': paid,
            'link_page': 'nakane',
            'link_query': f'date={intention_date}',
            'source': {'type': 'intention', 'id': intention['id']},
        })
    return rows


def _sacrament_receivables(data: dict, only_unpaid: bool) -> list[dict]:
    rows = []
    configurations = (
        ('weddings', 'vjencanje', 'couple', 'weddingDate'),
        ('funerals', 'pogreb', 'deceased', 'funeralDate'),
        ('baptisms', 'krsenje', 'childName', 'baptismDate'),
    )
    for collection_name, category, label_key, date_key in configurations:
        for record in data.get(collection_name, []):
            amount = float(record.get('stipend') or 0)
            paid = bool(record.get('stipendPaid'))
            if not _is_visible_amount(amount, paid, only_unpaid):
                continue
            event_date = record.get(date_key, '')
            rows.append({
                'id': f"{category}_{record['id']}",
                'direction': 'receivable',
                'category': category,
                'year': _year_from_iso(event_date),
                'amount': amount,
                'label': record.get(label_key, ''),
                'sublabel': event_date or '',
                'contact': (
                    record.get('parents')
                    or record.get('familyContact')
                    or record.get('couple', '')
                ),
                'dueDate': event_date,
                'paid': paid,
                'link_page': None,
                'link_query': '',
                'source': {'type': collection_name, 'id': record['id']},
            })
    return rows


def _formation_receivables(data: dict, only_unpaid: bool) -> list[dict]:
    rows = []
    for group in data.get('firstCommunion', []):
        amount = float(group.get('groupFee') or 0)
        paid = bool(group.get('groupFeePaid'))
        if not _is_visible_amount(amount, paid, only_unpaid):
            continue
        ceremony_date = group.get('ceremonyDate', '')
        rows.append({
            'id': f"pricest_{group['id']}",
            'direction': 'receivable',
            'category': 'prva-pricest',
            'year': int(group.get('year') or _year_from_iso(ceremony_date)),
            'amount': amount,
            'label': group.get('groupName') or 'Skupina prve pričesti',
            'sublabel': ceremony_date,
            'contact': '',
            'dueDate': ceremony_date,
            'paid': paid,
            'link_page': 'prva-pricest',
            'link_query': '',
            'source': {'type': 'firstCommunion', 'id': group['id']},
        })

    for group in data.get('confirmations', []):
        amount = float(group.get('groupFee') or 0)
        paid = bool(group.get('groupFeePaid'))
        if not _is_visible_amount(amount, paid, only_unpaid):
            continue
        ceremony_date = group.get('ceremonyDate', '')
        rows.append({
            'id': f"krizma_{group['id']}",
            'direction': 'receivable',
            'category': 'krizma',
            'year': int(group.get('year') or _year_from_iso(ceremony_date)),
            'amount': amount,
            'label': f"Krizma {group.get('year', '')}",
            'sublabel': f"{len(group.get('candidates') or [])} kandidata",
            'contact': '',
            'dueDate': ceremony_date,
            'paid': paid,
            'link_page': 'krizma',
            'link_query': f"year={group.get('year', '')}",
            'source': {'type': 'confirmations', 'id': group['id']},
        })
    return rows


def _manual_debt_rows(
    data: dict,
    *,
    direction: str,
    id_prefix: str,
    default_label: str,
    only_unpaid: bool,
) -> list[dict]:
    rows = []
    for debt in data.get('parishDebts', []):
        if (debt.get('direction') or direction) != direction:
            continue
        amount = float(debt.get('amount') or 0)
        paid = bool(debt.get('paid'))
        if not _is_visible_amount(amount, paid, only_unpaid):
            continue
        rows.append({
            'id': f"{id_prefix}_{debt['id']}",
            'direction': direction,
            'category': debt.get('category') or 'ostalo',
            'year': int(
                debt.get('year') or _year_from_iso(debt.get('dueDate'))
            ),
            'amount': amount,
            'label': debt.get('label') or default_label,
            'sublabel': debt.get('notes', ''),
            'contact': debt.get('contact', ''),
            'dueDate': debt.get('dueDate', ''),
            'paid': paid,
            'link_page': None,
            'link_query': '',
            'source': {'type': 'parishDebts', 'id': debt['id']},
        })
    return rows


def collect_receivables(data: dict, *, only_unpaid: bool = True) -> list[dict]:
    """Sastavi stabilne retke potraživanja iz svih poslovnih izvora."""
    rows = []
    rows.extend(_family_receivables(data, only_unpaid))
    rows.extend(_intention_receivables(data, only_unpaid))
    rows.extend(_sacrament_receivables(data, only_unpaid))
    rows.extend(_formation_receivables(data, only_unpaid))
    rows.extend(_manual_debt_rows(
        data,
        direction='receivable',
        id_prefix='misc',
        default_label='Stavka',
        only_unpaid=only_unpaid,
    ))
    return sort_debt_rows(rows)


def collect_payables(data: dict, *, only_unpaid: bool = True) -> list[dict]:
    """Sastavi ručne obveze župe iz ``parishDebts`` kolekcije."""
    return sort_debt_rows(_manual_debt_rows(
        data,
        direction='payable',
        id_prefix='pay',
        default_label='Obveza',
        only_unpaid=only_unpaid,
    ))


def sort_debt_rows(rows: list[dict]) -> list[dict]:
    """
    Redoslijed tablice: neplaćeno prije plaćenog, zatim novija godina,
    zatim kasniji datum dospijeća.

    Više uzastopnih `sorted` (stabilno) da prioritet statusa pobijedi
    godinu. Ne sortira na mjestu originalne liste ako je već nova.
    """
    rows = sorted(rows, key=lambda r: r.get('dueDate') or '', reverse=True)
    rows = sorted(rows, key=lambda r: -int(r.get('year') or 0))
    rows = sorted(rows, key=lambda r: r.get('paid', False))
    return rows


def collect_debts(
    data: dict,
    *,
    direction: str | None = None,
    only_unpaid: bool = True,
) -> list[dict]:
    """
    Potraživanja, obveze ili oboje, za analitiku nadzorne ploče.

    Bez `direction` spaja oba smjera i ponovno sortira. `pregled` koristi
    ovu funkciju umjesto da zove dva collectora.

    Args:
        data: Parish dict.
        direction: `receivable`, `payable` ili None za oboje.
        only_unpaid: Proslijeđuje se collectorima.

    Returns:
        Lista redaka duga.
    """
    if direction == 'receivable':
        return collect_receivables(data, only_unpaid=only_unpaid)
    if direction == 'payable':
        return collect_payables(data, only_unpaid=only_unpaid)
    return sort_debt_rows(
        collect_receivables(data, only_unpaid=only_unpaid)
        + collect_payables(data, only_unpaid=only_unpaid)
    )


def years_from_debts(rows: list[dict]) -> list[int]:
    """
    Godine za filter na ekranu dugovanja.

    Uvijek uključuje tekuću i prošlu godinu, čak i ako nema stavki,
    da se lukno nove godine može odabrati prije prvog unosa.
    """
    years = {r['year'] for r in rows if r.get('year')}
    cur = date.today().year
    years.add(cur)
    years.add(cur - 1)
    return sorted(years, reverse=True)


def filter_debts(rows: list[dict], filters: dict) -> list[dict]:
    """
    Filtrira već sastavljene retke (kategorija, godina, status, tekst).

    Status `unpaid` je zadani prikaz. Pretraga gleda naziv, kontakt,
    podnaslov i hrvatski naziv kategorije (`cat_meta`), ne sirovi id.

    Args:
        rows: Izlaz `collect_*`.
        filters: `category`, `year`, `status`, `q`; `all` isključuje filter.

    Returns:
        Nova lista; `rows` se ne mutira osim što se kopira na početku.
    """
    out = list(rows)
    cat = filters.get('category') or 'all'
    if cat != 'all':
        out = [r for r in out if r.get('category') == cat]
    year = filters.get('year') or 'all'
    if year != 'all':
        try:
            y = int(year)
            out = [r for r in out if r.get('year') == y]
        except ValueError:
            pass
    status = filters.get('status') or 'unpaid'
    if status == 'unpaid':
        out = [r for r in out if not r.get('paid')]
    elif status == 'paid':
        out = [r for r in out if r.get('paid')]
    q = (filters.get('q') or '').strip().lower()
    if q:
        def matches(r):
            meta = cat_meta(r.get('category', ''), r.get('direction', 'receivable'))
            hay = ' '.join([
                r.get('label', ''),
                r.get('contact', ''),
                r.get('sublabel', ''),
                meta.get('label', ''),
            ]).lower()
            return q in hay
        out = [r for r in out if matches(r)]
    return out


def summarize(rows: list[dict], direction: str) -> dict:
    """
    Sažetak trenutno prikazanih redaka (nakon filtera).

    Zbroj i broj neplaćenih idu u kartice; `by_category` puni sve
    poznate kategorije tog smjera nulama da predložak ima stabilan red.
    Plaćeni retci ulaze samo u `paid_count`.

    Args:
        rows: Filtrirana lista.
        direction: Bira katalog kategorija.

    Returns:
        `total_unpaid`, `unpaid_count`, `paid_count`, `by_category`.
    """
    unpaid = [r for r in rows if not r.get('paid')]
    total_unpaid = sum(float(r.get('amount') or 0) for r in unpaid)
    cats = PAYABLE_CATEGORIES if direction == 'payable' else RECEIVABLE_CATEGORIES
    by_category: dict[str, dict] = {c['id']: {'count': 0, 'sum': 0.0} for c in cats}
    for r in unpaid:
        cid = r.get('category') or 'ostalo'
        if cid not in by_category:
            by_category[cid] = {'count': 0, 'sum': 0.0}
        by_category[cid]['count'] += 1
        by_category[cid]['sum'] += float(r.get('amount') or 0)
    return {
        'total_unpaid': total_unpaid,
        'unpaid_count': len(unpaid),
        'paid_count': sum(1 for r in rows if r.get('paid')),
        'by_category': by_category,
    }


def debts_page_context(data: dict, request) -> dict:
    """
    Kontekst predloška stranice dugovanja.

    GET `view`: `prema-zupi` (potraživanja) ili `zupa-duguje` (obveze).
    Učitava sve retke smjera (`only_unpaid=False`) pa filtrira, da se
    plaćeno može uključiti izbornikom. Brojači na tabovima uvijek broje
    samo neplaćeno, neovisno o filteru tablice.

    Poziva je `financije.page_contexts`. Ne mijenja `data`.

    Args:
        data: Parish dict.
        request: GET `view`, `cat`, `year`, `status`, `q`.

    Returns:
        Ključevi `debts_*` za predložak.
    """
    view = request.GET.get('view', 'prema-zupi')
    if view not in ('prema-zupi', 'zupa-duguje'):
        view = 'prema-zupi'
    direction = 'payable' if view == 'zupa-duguje' else 'receivable'
    filters = {
        'category': request.GET.get('cat', 'all'),
        'year': request.GET.get('year', 'all'),
        'status': request.GET.get('status', 'unpaid'),
        'q': request.GET.get('q', ''),
    }
    receivable_rows = collect_receivables(data, only_unpaid=False)
    payable_rows = collect_payables(data, only_unpaid=False)
    all_rows = (
        payable_rows if direction == 'payable' else receivable_rows
    )
    filtered = filter_debts(all_rows, filters)
    summary = summarize(filtered, direction)
    cats = PAYABLE_CATEGORIES if direction == 'payable' else RECEIVABLE_CATEGORIES
    receivable_cnt = sum(not row.get('paid') for row in receivable_rows)
    payable_cnt = sum(not row.get('paid') for row in payable_rows)
    return {
        'debts_view': view,
        'debts_direction': direction,
        'debts_filters': filters,
        'debts_rows': filtered,
        'debts_all_rows': all_rows,
        'debts_years': years_from_debts(all_rows),
        'debts_summary': summary,
        'debts_categories': cats,
        'debts_receivable_count': receivable_cnt,
        'debts_payable_count': payable_cnt,
    }
