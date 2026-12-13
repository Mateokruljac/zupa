"""HILP liturgija dana — hrvatska čitanja s hilp.hr (HTML scrape + cache)."""
from __future__ import annotations

import html as html_lib
import re
import urllib.error
import urllib.request
from datetime import date

from django.core.cache import cache

HILP_BASE = 'https://hilp.hr/liturgija-dana/'
MAX_HILP_RESPONSE_BYTES = 2 * 1024 * 1024


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never follow a provider redirect to an unvalidated destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

# Slug bez dijakritike (WordPress permalink).
WEEKDAY_SLUG = (
    'ponedjeljak',
    'utorak',
    'srijeda',
    'cetvrtak',
    'petak',
    'subota',
    'nedjelja',
)

# (prefix u HTML naslovu, natpis koji ide u JSON)
READING_KEYS = (
    ('prvo čitanje', 'Prvo čitanje'),
    ('otpjevni psalam', 'Otpjevni psalam'),
    ('drugo čitanje', 'Drugo čitanje'),
    ('aleluja', 'Aleluja'),
    ('evanđelje', 'Evanđelje'),
)


def hilp_url(iso: str) -> str:
    """Javni URL za datum: ``…/cetvrtak-25-12-2025/``.

    Query ``?god=&mj=&dan=`` HILP više ne poštuje (preusmjerava na danas).
    """
    year, month, day = (int(part) for part in iso.split('-')[:3])
    entry_date = date(year, month, day)
    slug = f'{WEEKDAY_SLUG[entry_date.weekday()]}-{day}-{month}-{year}'
    return f'{HILP_BASE}{slug}/'


def _page_matches_date(html: str, iso: str) -> bool:
    """Je li u HTML-u naslov traženog datuma (npr. ``25. 12. 2025``)."""
    year, month, day = (int(part) for part in iso.split('-')[:3])
    needle = f'{day}. {month}. {year}'
    return needle in html


def _strip_html(fragment: str) -> str:
    """HTML blurb → običan tekst (``<br>`` postaje novi red)."""
    text = re.sub(r'<br\s*/?>', '\n', fragment or '', flags=re.I)
    text = re.sub(r'<[^>]+>', '', text)
    return html_lib.unescape(text).strip()


def _parse_blurbs(html: str) -> list[tuple[str, str]]:
    """Divi Divi themesa: par (naslov h4, opis).

    Stari HTML ima ``<span>`` unutar h4; noviji često nema.
    """
    pattern = re.compile(
        r'<h4 class="et_pb_module_header">(?:<span>)?(.*?)(?:</span>)?</h4>\s*'
        r'<div class="et_pb_blurb_description">(.*?)</div>',
        re.S | re.I,
    )
    return [(_strip_html(h), _strip_html(d)) for h, d in pattern.findall(html)]


def _is_reading_header(header: str) -> str | None:
    """Ako je naslov čitanje, vrati kanonski natpis; inače None."""
    low = header.lower().rstrip(':').strip()
    for key, label in READING_KEYS:
        if low == key or low.startswith(key):
            return label
    return None


def _is_section_boundary(header: str) -> bool:
    """Sljedeći blurb je novo poglavlje — prestani skupljati tijelo čitanja."""
    low = header.lower()
    if _is_reading_header(header):
        return True
    return any(
        token in low
        for token in (
            'misna čitanja',
            'boja liturgijskog',
            'imendani',
            'misao iz evanđelja',
            'ponedjeljak',
            'utorak',
            'srijeda',
            'četvrtak',
            'petak',
            'subota',
            'nedjelja',
            'svagdan',
            'tjedan kroz godinu',
            'tjedan psaltira',
        )
    )


def _parse_hilp_html(html: str) -> dict:
    """Iz HTML-a dana izvuci čitanja, misao i tjedan."""
    blurbs = _parse_blurbs(html)
    readings: list[dict] = []
    gospel_thought = ''
    reading_refs = ''
    liturgical_week = ''
    psalter_week = ''

    i = 0
    while i < len(blurbs):
        header, desc = blurbs[i]
        low = header.lower()

        if 'misao iz evanđelja' in low:
            gospel_thought = desc or header
            i += 1
            continue
        if low.startswith('misna čitanja'):
            reading_refs = desc.split('\n')[0].strip()  # prvi red = kratke reference
            i += 1
            continue
        if 'tjedan kroz godinu' in low:
            liturgical_week = desc or header
            i += 1
            continue
        if 'tjedan psaltira' in low:
            psalter_week = desc or header
            i += 1
            continue
        if 'boja liturgijskog' in low:
            i += 1
            continue

        label = _is_reading_header(header)
        if label:
            ref = desc.split('\n')[0].strip()
            body_parts: list[str] = []
            j = i + 1
            # Tijelo čitanja su sljedeći blurbs do sljedećeg naslova.
            while j < len(blurbs):
                nh, nd = blurbs[j]
                if _is_reading_header(nh) or _is_section_boundary(nh):
                    break
                if nd:
                    body_parts.append(nd)
                j += 1
            body = '\n\n'.join(body_parts).strip()
            text = body if body else ref
            if ref and body and ref not in body[:40]:
                text = f'{ref}\n\n{body}'
            if text:
                readings.append({'label': label, 'text': text, 'reference': ref})
            i = j
            continue

        i += 1

    return {
        'gospelThought': gospel_thought,
        'readingRefs': reading_refs,
        'liturgicalWeekHr': liturgical_week,
        'psalterWeekHr': psalter_week,
        'readings': readings,
    }


def fetch_hilp_day(iso: str) -> dict | None:
    """Dohvati i parsiraj dan; 24 h cache. None ako mreža ili prazna stranica."""
    cache_key = f'hilp_day_v3_{iso}'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    url = hilp_url(iso)
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Pastoral/1.0 (+zupa)'})
        opener = urllib.request.build_opener(_NoRedirectHandler())
        with opener.open(req, timeout=25) as resp:
            content_type = resp.headers.get_content_type()
            if content_type != 'text/html':
                return None
            body = resp.read(MAX_HILP_RESPONSE_BYTES + 1)
            if len(body) > MAX_HILP_RESPONSE_BYTES:
                return None
            html = body.decode('utf-8', errors='replace')
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeEncodeError, ValueError):
        return None

    if not _page_matches_date(html, iso):
        return None

    parsed = _parse_hilp_html(html)
    if not parsed.get('readings') and not parsed.get('gospelThought'):
        return None  # HTML se promijenio ili dan još nije objavljen

    parsed['hilpUrl'] = url
    cache.set(cache_key, parsed, 60 * 60 * 24)
    return parsed
