import json
import re
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from .decorators import pastoral_login_required
from .page_actions.dispatcher import handle_page_post
from financije.forms import CashbookEntryForm, DonationForm, InvoiceForm, ParishDebtForm
from financije.ledgers import LEDGER_CRKVENI, LEDGER_GRADNJA, LEDGER_KOLEKTE
from isprave.document_print import document_print_response
from isprave.page_forms import attach_isprave_forms
from sakramenti.page_forms import attach_sacrament_forms
from ured.page_forms import attach_ured_forms
from zupa_vjernici.page_forms import attach_parish_community_forms
from .page_handlers import build_page_context
from .services.data import ParishDataService
from .services.admin_interface_theme import synchronize_admin_interface_theme
from django_multitenant.schema import with_tenant_schema

from .view_modules.authentication import (  # noqa: F401
    admin_login_redirect_view,
    index_view,
    login_view,
    logout_view,
    web_manifest_view,
)
from .view_modules.public_forms import (  # noqa: F401
    PUBLIC_FORMS,
    public_form_view,
    public_index_view,
    public_privacy_view,
    public_terms_view,
)

ADMIN_PAGES = {
     'blagajna', 'dugovanja', 'financijska-izvjestaja',
    'javne-prijave', 'kalendar', 'krizma',
    'krsenja', 'maticne-knjige', 'mise', 'nakane', 'obitelji', 'obitelji-izvjestaj',
    'pogrebi', 'pomazanje', 'posjete', 'postavke', 'potvrde', 'prva-pricest', 'racuni',
     'ulice', 'vijeca', 'vjencanja', 'zupni-listic', 'podsjetnici',
}

THEME_COLOR_PATTERN = re.compile(r'^#[0-9a-fA-F]{6}$')
THEME_PRESET_PATTERN = re.compile(r'^[a-z0-9-]{1,40}$')
THEME_COLOR_KEYS = frozenset({
    'primaryColor', 'accentColor', 'bgColor', 'bgPatternColor',
})

REMOVED_PAGE_REDIRECTS = {
    'zadaci': 'kalendar',
    'podsjetnici': 'kalendar',
    'poruke': 'dashboard',
    'korisnici': 'dashboard',
    'sigurnost': 'dashboard',
    'komunikacija': 'dashboard',
    'dokumenti': 'potvrde',
    'formulari': 'potvrde',
    'dekanat': 'dashboard',
    'operativno-srediste': 'dashboard',
}

PAGE_TEMPLATE_NAMES = {
    'kalendar': 'ured/pages/kalendar.html',
    'nakane': 'liturgija/pages/nakane.html',
    'obitelji': 'zupa_vjernici/pages/obitelji.html',
    'obitelji-izvjestaj': 'zupa_vjernici/pages/obitelji_izvjestaj.html',
    'krizma': 'sakramenti/pages/krizma.html',
    'krsenja': 'sakramenti/pages/krsenja.html',
    'vjencanja': 'sakramenti/pages/vjencanja.html',
    'pogrebi': 'sakramenti/pages/pogrebi.html',
    'pomazanje': 'sakramenti/pages/pomazanje.html',
    'dugovanja': 'financije/pages/dugovanja.html',
    'prva-pricest': 'sakramenti/pages/prva-pricest.html',
    'mise': 'liturgija/pages/mise.html',
    'vijeca': 'ured/pages/vijeca.html',
    'podsjetnici': 'ured/pages/podsjetnici.html',
    'postavke': 'ured/pages/postavke.html',
    'zupni-listic': 'liturgija/pages/zupni-listic.html',
    'ulice': 'zupa_vjernici/pages/ulice.html',
    'blagajna': 'financije/pages/blagajna.html',
    'racuni': 'financije/pages/racuni.html',
    'javne-prijave': 'ured/pages/javne-prijave.html',
    'financijska-izvjestaja': 'financije/pages/financijska-izvjestaja.html',
    'potvrde': 'isprave/pages/potvrde.html',
    'maticne-knjige': 'isprave/pages/maticne-knjige.html',
    'posjete': 'zupa_vjernici/pages/posjete.html',
}


def _add_standard_forms_to_page_context(
    page: str,
    parish_data_service: ParishDataService,
    page_context: dict,
) -> None:
    if page == 'dugovanja':
        page_context['debt_form'] = ParishDebtForm()
    elif page == 'blagajna':
        current_ledger = page_context.get('cashbook_ledger') or LEDGER_CRKVENI
        donation_purpose = (
            current_ledger
            if current_ledger in {LEDGER_CRKVENI, LEDGER_GRADNJA, LEDGER_KOLEKTE}
            else LEDGER_CRKVENI
        )
        page_context['cashbook_form'] = CashbookEntryForm(initial={
            'date': parish_data_service.today_iso(),
            'ledger': current_ledger,
        })
        page_context['donation_form'] = DonationForm(initial={
            'date': parish_data_service.today_iso(),
            'purpose': donation_purpose,
        })
    elif page == 'racuni':
        page_context['invoice_form'] = InvoiceForm()


def _build_admin_page_context(
    request,
    page: str,
    parish_data_service: ParishDataService,
) -> dict:
    page_context = build_page_context(request, page)
    page_context['current_page'] = page
    forms_attached = attach_parish_community_forms(
        request,
        page,
        parish_data_service,
        page_context,
    )
    forms_attached = forms_attached or attach_sacrament_forms(page, page_context)
    forms_attached = forms_attached or attach_isprave_forms(
        request, page, parish_data_service, page_context,
    )
    forms_attached = forms_attached or attach_ured_forms(
        request, page, parish_data_service, page_context,
    )
    if not forms_attached:
        _add_standard_forms_to_page_context(
            page,
            parish_data_service,
            page_context,
        )
    return page_context


@pastoral_login_required
def app_view(request):
    """Kompatibilni alias — nadzorna ploča živi u pregled:dashboard."""
    return redirect('pregled:dashboard')


def _resolve_admin_page(request, page: str):
    if page not in REMOVED_PAGE_REDIRECTS:
        return page, None

    target = REMOVED_PAGE_REDIRECTS[page]
    if target == 'dashboard':
        return target, redirect('pastoral:app')
    if request.method == 'POST':
        return target, None

    redirect_url = reverse('pastoral:page', kwargs={'page': target})
    query_parameters = request.GET.copy()
    if page == 'podsjetnici':
        query_parameters['view'] = 'reminders'
    query_string = query_parameters.urlencode()
    if query_string:
        redirect_url = f'{redirect_url}?{query_string}'
    return target, redirect(redirect_url)


def _document_action_response(
    request,
    page: str,
    action: str | None,
    parish_data_service: ParishDataService,
):
    if page != 'potvrde':
        return None
    if action == 'preview_document':
        from isprave.services.documents import get_template

        template_id = request.POST.get('template_id', '')
        document_template = get_template(template_id)
        query_parameters = {'tpl': template_id, 'preview': '1'}
        if document_template:
            for field_name in document_template.get('fields') or []:
                field_value = request.POST.get(f'field_{field_name}', '')
                if field_value:
                    query_parameters[field_name] = field_value
        return redirect(f'{request.path}?{urlencode(query_parameters)}')
    if action == 'print_document':
        return document_print_response(request, parish_data_service)
    return None


def _page_post_response(
    request,
    page: str,
    parish_data_service: ParishDataService,
):
    action = request.POST.get('action')
    document_response = _document_action_response(
        request,
        page,
        action,
        parish_data_service,
    )
    if document_response is not None:
        return document_response
    if not handle_page_post(request, page, parish_data_service):
        return None

    json_response = getattr(request, 'pastoral_json_response', None)
    if json_response is not None:
        status = 200 if json_response.get('ok') else 400
        return JsonResponse(json_response, status=status)
    return redirect(request.get_full_path())


@pastoral_login_required
@require_http_methods(['GET', 'POST'])
def admin_page_view(request, page: str):
    page, removed_page_response = _resolve_admin_page(request, page)
    if removed_page_response is not None:
        return removed_page_response
    if page not in ADMIN_PAGES:
        raise Http404()

    parish_data_service = ParishDataService.for_request(request)
    if request.method == 'POST':
        post_response = _page_post_response(
            request,
            page,
            parish_data_service,
        )
        if post_response is not None:
            return post_response

    page_context = _build_admin_page_context(
        request,
        page,
        parish_data_service,
    )
    template_name = PAGE_TEMPLATE_NAMES[page]
    return render(request, template_name, page_context)


@login_required
@require_POST
@with_tenant_schema
def save_theme_view(request):
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'invalid_json'}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({'ok': False, 'error': 'invalid_payload'}, status=400)

    invalid_colors = [
        key for key in THEME_COLOR_KEYS
        if key in payload and not THEME_COLOR_PATTERN.fullmatch(str(payload[key]))
    ]
    if invalid_colors:
        return JsonResponse({'ok': False, 'error': 'invalid_theme'}, status=400)
    if (
        'colorScheme' in payload
        and payload['colorScheme'] not in {'light', 'dark'}
    ):
        return JsonResponse({'ok': False, 'error': 'invalid_theme'}, status=400)
    if (
        'themePresetId' in payload
        and not THEME_PRESET_PATTERN.fullmatch(str(payload['themePresetId']))
    ):
        return JsonResponse({'ok': False, 'error': 'invalid_theme'}, status=400)
    if 'customTheme' in payload and not isinstance(payload['customTheme'], bool):
        return JsonResponse({'ok': False, 'error': 'invalid_theme'}, status=400)

    parish_data_service = ParishDataService.for_request(request)
    parish_settings = parish_data_service.load_settings()
    for key in (
        'primaryColor', 'accentColor', 'bgColor', 'bgPatternColor',
        'themePresetId', 'customTheme', 'colorScheme',
    ):
        if key in payload:
            parish_settings[key] = payload[key]
    parish_data_service.save_settings(parish_settings)
    synchronize_admin_interface_theme(
        parish_settings.get('primaryColor'),
        parish_settings.get('accentColor'),
    )
    return JsonResponse({'ok': True})


def legacy_redirect(request, target):
    mapping = {
        'login.html': 'pastoral:login',
        'app.html': 'pastoral:app',
        'index.html': 'pastoral:index',
    }
    if target in mapping:
        return redirect(mapping[target])
    if target.startswith('pages/'):
        page = target.replace('pages/', '').replace('.html', '')
        if page in REMOVED_PAGE_REDIRECTS:
            redirected_page = REMOVED_PAGE_REDIRECTS[page]
            if redirected_page == 'dashboard':
                return redirect('pastoral:app')
            return redirect('pastoral:page', page=redirected_page)
        if page in ADMIN_PAGES:
            return redirect('pastoral:page', page=page)
    if target.startswith('public/'):
        rest = target.replace('public/', '')
        if rest == 'index.html':
            return redirect('pastoral:public_index')
        name = rest.replace('.html', '')
        if name in PUBLIC_FORMS:
            return redirect('pastoral:public_form', form=name)
    from django.http import Http404
    raise Http404()
