"""Standalone, tenant-safe HTML pages for HTTP errors."""
from __future__ import annotations

from django.db import connection
from django.http import Http404, HttpResponse
from django.template.loader import get_template
from django.urls import NoReverseMatch, reverse
from django_tenants.utils import get_public_schema_name


ERROR_PAGES = {
    400: {
        'title': 'Neispravan zahtjev',
        'message': 'Poslužitelj ne može obraditi poslani zahtjev. Provjerite unesene podatke i pokušajte ponovno.',
        'reload': False,
    },
    401: {
        'title': 'Potrebna je prijava',
        'message': 'Za otvaranje ove stranice morate se prijaviti odgovarajućim korisničkim računom.',
        'reload': False,
    },
    403: {
        'title': 'Pristup nije dopušten',
        'message': 'Prijavljeni račun nema ovlast za ovu stranicu ili poslovnu radnju.',
        'reload': False,
    },
    404: {
        'title': 'Stranica nije pronađena',
        'message': 'Poveznica možda više nije važeća ili je adresa pogrešno unesena.',
        'reload': False,
    },
    405: {
        'title': 'Metoda zahtjeva nije dopuštena',
        'message': 'Ova stranica ne podržava način na koji je zahtjev poslan. Vratite se i pokušajte ponovno.',
        'reload': False,
    },
    408: {
        'title': 'Zahtjev je istekao',
        'message': 'Poslužitelj nije primio cijeli zahtjev na vrijeme. Provjerite vezu i pokušajte ponovno.',
        'reload': True,
    },
    409: {
        'title': 'Podaci su se u međuvremenu promijenili',
        'message': 'Zahtjev je u sukobu s trenutačnim stanjem zapisa. Osvježite stranicu prije nastavka.',
        'reload': True,
    },
    429: {
        'title': 'Previše zahtjeva',
        'message': 'Dosegnuto je privremeno ograničenje. Pričekajte kratko i zatim pokušajte ponovno.',
        'reload': True,
    },
    500: {
        'title': 'Nešto nije prošlo kako treba',
        'message': 'Zahtjev nije dovršen. Pokušajte ponovno, a ako se problem ponovi, obratite se podršci.',
        'reload': True,
    },
    501: {
        'title': 'Funkcionalnost nije dostupna',
        'message': 'Poslužitelj još ne podržava traženu funkcionalnost.',
        'reload': False,
    },
    502: {
        'title': 'Neispravan odgovor poslužitelja',
        'message': 'Ulazni poslužitelj primio je neispravan odgovor aplikacije. Pokušajte ponovno malo kasnije.',
        'reload': True,
    },
    503: {
        'title': 'Usluga je privremeno nedostupna',
        'message': 'Aplikacija se održava ili je trenutačno preopterećena. Pokušajte ponovno malo kasnije.',
        'reload': True,
    },
    504: {
        'title': 'Poslužitelj nije odgovorio na vrijeme',
        'message': 'Jedna od potrebnih usluga nije odgovorila unutar dopuštenog vremena.',
        'reload': True,
    },
}


def _is_public_schema() -> bool:
    return getattr(connection, 'schema_name', None) == get_public_schema_name()


def _safe_home_url(request) -> str:
    request_urlconf = getattr(request, 'urlconf', None)
    if _is_public_schema():
        candidates = ('control_plane_admin:index',)
        fallback = '/admin/'
    elif getattr(request.user, 'is_authenticated', False):
        candidates = ('pastoral:app',)
        fallback = '/app/'
    else:
        candidates = ('pastoral:login',)
        fallback = '/login/'
    for candidate in candidates:
        try:
            return reverse(candidate, urlconf=request_urlconf)
        except NoReverseMatch:
            continue
    return fallback


def error_response(request, status_code: int) -> HttpResponse:
    """Render a known status without project context processors or tenant data."""
    page = ERROR_PAGES.get(status_code)
    if page is None:
        raise Http404('Nepodržana oznaka HTTP pogreške.')
    is_control_plane = _is_public_schema()
    context = {
        'error_code': str(status_code),
        'page_title': page['title'],
        'error_message': page['message'],
        'home_url': _safe_home_url(request),
        'show_reload_action': page['reload'],
        'brand_eyebrow': 'Upravljanje tenantima' if is_control_plane else 'Župni ured',
        'brand_name': 'e-Župa' if is_control_plane else 'Pastoral',
        'error_eyebrow': 'Zahtjev nije moguće dovršiti',
    }
    rendered_page = get_template('errors/error_page.html').render(context)
    response = HttpResponse(rendered_page, status=status_code)
    response['Cache-Control'] = 'private, no-store'
    return response


def bad_request(request, exception=None):
    return error_response(request, 400)


def unauthorized(request):
    return error_response(request, 401)


def permission_denied(request, exception=None):
    return error_response(request, 403)


def csrf_failure(request, reason=''):
    return permission_denied(request)


def page_not_found(request, exception=None):
    return error_response(request, 404)


def method_not_allowed(request):
    return error_response(request, 405)


def request_timeout(request):
    return error_response(request, 408)


def conflict(request):
    return error_response(request, 409)


def too_many_requests(request):
    return error_response(request, 429)


def server_error(request):
    return error_response(request, 500)


def not_implemented(request):
    return error_response(request, 501)


def bad_gateway(request):
    return error_response(request, 502)


def service_unavailable(request):
    return error_response(request, 503)


def gateway_timeout(request):
    return error_response(request, 504)


def error_preview(request, status_code: int):
    """Development-only route registered by the project URL configurations."""
    return error_response(request, status_code)
