from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST
from django_ratelimit.decorators import ratelimit

from pastoral.forms import LoginForm, OtpVerifyForm
from pastoral.services.data import ParishDataService
from pastoral.services.otp import send_login_code, verify_login_code
from pastoral.services.tenant_access import active_user_and_membership
from pastoral.web_manifest_data import WEB_MANIFEST
from pastoral.models import ParishMembership
from django_multitenant.schema import with_tenant_schema

TECHNICAL_ADMIN_ROLES = frozenset({'zupnik', 'upravitelj'})


@with_tenant_schema
def ensure_technical_admin_access(user, role):
    """Župnik i upravitelj smiju u tehničku administraciju (`is_staff`).

    OTP prijava u Pastoral ne postavlja staff sama od sebe; bez ovoga
    `/admin/` javlja da nema ovlasti iako je korisnik prijavljen.
    """
    if role not in TECHNICAL_ADMIN_ROLES or user.is_staff:
        return user
    user.is_staff = True
    user.save(update_fields=['is_staff'])
    return user


def web_manifest_view(request):
    """PWA manifest — zamjena za static/manifest.json."""
    return JsonResponse(WEB_MANIFEST)


def index_view(request):
    return redirect('pastoral:login')


def _render_login_page(request, context, *, status=200):
    requested_destination = request.GET.get('next', '')
    login_context = {
        'parish_settings': ParishDataService.for_request(request).load_settings(),
        'technical_admin_login': requested_destination.startswith('/admin/'),
        **context,
    }
    return render(request, 'pastoral/login.html', login_context, status=status)


def _login_destination(request, authenticated_user):
    requested_destination = (
        request.GET.get('next')
        or request.POST.get('next')
        or ''
    )
    destination_is_safe = url_has_allowed_host_and_scheme(
        requested_destination,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    )
    if not destination_is_safe:
        return reverse('pastoral:app')
    tenant_role = getattr(getattr(request, 'tenant_context', None), 'role', '')
    if requested_destination.startswith('/admin/') and tenant_role not in TECHNICAL_ADMIN_ROLES:
        messages.warning(
            request,
            'Nemate ovlasti za tehničku administraciju.',
        )
        return reverse('pastoral:app')
    return requested_destination


@require_http_methods(['GET'])
def admin_login_redirect_view(request):
    requested_destination = request.GET.get('next') or reverse('admin:index')
    destination_is_safe_admin_path = (
        requested_destination.startswith('/admin/')
        and url_has_allowed_host_and_scheme(
            requested_destination,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
    )
    if not destination_is_safe_admin_path:
        requested_destination = reverse('admin:index')
    login_url = reverse('pastoral:login')
    return redirect(
        f'{login_url}?{urlencode({"next": requested_destination})}',
    )


def _otp_login_context(
    *,
    email: str,
    recipient: str,
    verification_form=None,
) -> dict:
    return {
        'otp_mode': True,
        'otp_form': verification_form or OtpVerifyForm(),
        'form': LoginForm(),
        'email': email,
        'otp_recipient': recipient,
    }


def _verify_pending_login(request, pending_login: dict):
    verification_form = OtpVerifyForm(request.POST)
    if verification_form.is_valid():
        code_is_valid, verification_status = verify_login_code(
            pending_login['email'],
            pending_login['role'],
            verification_form.cleaned_data['code'],
            challenge_id=pending_login.get('challenge_id'),
        )
        if code_is_valid:
            user, membership = active_user_and_membership(pending_login['email'])
            if user is None or membership is None:
                request.session.pop('otp_pending', None)
                messages.error(request, 'Pristup ovoj župi nije aktivan.')
                return _render_login_page(request, {
                    'form': LoginForm(),
                    'otp_form': OtpVerifyForm(),
                }, status=403)
            ensure_technical_admin_access(user, membership.role)
            login(request, user)
            request.tenant_context = membership
            request.parish = membership.parish
            request.session.pop('otp_pending', None)
            role_label = dict(ParishMembership.Role.choices).get(
                membership.role,
                membership.role,
            )
            messages.success(request, f'Dobrodošli, {role_label}.')
            return redirect(_login_destination(request, user))

        verification_messages = {
            'expired': 'Kod je istekao. Zatražite novi kod.',
            'missing': 'Kod više nije aktivan. Zatražite novi kod.',
            'locked': 'Previše neispravnih pokušaja. Zatražite novi kod.',
            'access_denied': 'Pristup ovoj župi nije aktivan.',
        }
        messages.error(
            request,
            verification_messages.get(
                verification_status,
                'Neispravan kod. Pokušajte ponovo.',
            ),
        )
    return _render_login_page(
        request,
        _otp_login_context(
            email=pending_login.get('email'),
            recipient='',
            verification_form=verification_form,
        ),
    )


def _request_login_code(request, login_form: LoginForm):
    email_address = login_form.cleaned_data['email'].lower()
    email_was_sent, email_result = send_login_code(
        request,
        email=email_address,
    )
    if not email_was_sent:
        messages.error(request, 'Kod trenutačno nije moguće poslati.')
        return _render_login_page(request, {
            'form': login_form,
            'otp_form': OtpVerifyForm(),
        })

    recipient = email_result.get(
        'recipient',
        '',
    )
    messages.success(request, email_result.get('message'))
    return _render_login_page(
        request,
        _otp_login_context(email=email_address, recipient=recipient),
    )


@require_http_methods(['GET', 'POST'])
@ratelimit(key='ip', rate='10/m', method='POST', block=False)
@with_tenant_schema
def login_view(request):
    if request.user.is_authenticated:
        return redirect(_login_destination(request, request.user))

    if getattr(request, 'limited', False):
        messages.error(request, 'Previše pokušaja. Pričekajte minutu pa pokušajte ponovno.')
        return _render_login_page(request, {
            'form': LoginForm(),
            'otp_form': OtpVerifyForm(),
        }, status=429)

    pending_login = request.session.get('otp_pending')
    if pending_login and request.method == 'POST' and 'code' in request.POST:
        return _verify_pending_login(request, pending_login)

    login_form = LoginForm(request.POST or None)
    if request.method == 'POST' and login_form.is_valid():
        return _request_login_code(request, login_form)

    return _render_login_page(request, {
        'form': login_form,
        'otp_form': OtpVerifyForm(),
    })


@require_POST
@login_required
def logout_view(request):
    logout(request)
    messages.info(request, 'Odjavljeni ste.')
    return redirect('pastoral:login')
