import secrets
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from pastoral.models import OtpChallenge, ParishMembership
from pastoral.services.data import ParishDataService
from pastoral.services.mail import send_otp_login_email
from django_multitenant.schema import with_tenant_schema
from pastoral.services.tenant_access import active_user_and_membership


logger = logging.getLogger(__name__)
DUMMY_OTP_HASH = make_password('not-a-real-otp')


def _role_label(role: str) -> str:
    return dict(ParishMembership.Role.choices).get(role, role)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _mask_email(email: str) -> str:
    local, separator, domain = email.partition('@')
    if not separator:
        return ''
    visible = local[:1]
    return f'{visible}{"*" * max(3, len(local) - 1)}@{domain}'


def _public_delivery_result(email: str) -> dict:
    return {
        'ok': True,
        'recipient': _mask_email(email),
        'message': (
            'Ako je račun aktivan za ovu župu, kod za prijavu je poslan.'
        ),
    }


def _set_pending_session(request, *, email, role='', challenge_id=None):
    request.session['otp_pending'] = {
        'email': email,
        'role': role,
        'challenge_id': challenge_id,
    }


@transaction.atomic
@with_tenant_schema
def send_login_code(request, *, email: str) -> tuple[bool, dict]:
    """Generira kod, šalje ga mailom i pamti pending sesiju.

    Vraća ``(True, {recipient, ...})`` ili ``(False, {error, ...})``.
    """
    normalized_email = _normalize_email(email)
    public_result = _public_delivery_result(normalized_email)
    user, membership = active_user_and_membership(normalized_email)
    if user is None or membership is None:
        # Burn one password-hash operation to reduce the easiest timing signal.
        check_password('000000', DUMMY_OTP_HASH)
        _set_pending_session(request, email=normalized_email)
        return True, public_result

    role = membership.role
    now = timezone.now()
    cooldown_seconds = getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 60)

    latest = (
        OtpChallenge.objects.select_for_update()
        .filter(email=normalized_email, role=role, used=False)
        .order_by('-created_at')
        .first()
    )
    if latest is not None:
        retry_at = latest.created_at + timedelta(seconds=cooldown_seconds)
        if retry_at > now:
            _set_pending_session(
                request,
                email=normalized_email,
                role=role,
                challenge_id=latest.pk,
            )
            return True, public_result

    OtpChallenge.objects.filter(
        email=normalized_email,
        role=role,
        used=False,
    ).update(used=True)

    code = f'{secrets.randbelow(1_000_000):06d}'
    challenge = OtpChallenge.objects.create(
        email=normalized_email,
        code=make_password(code),
        role=role,
        expires_at=now + timedelta(
            minutes=getattr(settings, 'OTP_TTL_MINUTES', 10),
        ),
    )

    parish_settings = ParishDataService(membership.parish).load_settings()
    recipient = getattr(settings, 'OTP_DELIVERY_OVERRIDE', '') or normalized_email
    try:
        send_otp_login_email(
            to_email=recipient,
            otp_code=code,
            user_email=normalized_email,
            role_label=_role_label(role),
            parish_name=(
                parish_settings.get('shortName')
                or parish_settings.get('name')
                or 'Pastoral'
            ),
            ttl_minutes=getattr(settings, 'OTP_TTL_MINUTES', 10),
            primary_color=parish_settings.get('primaryColor', '#5c2e3a'),
            accent_color=parish_settings.get('accentColor', '#b8922a'),
            parish_email=parish_settings.get('email', ''),
        )
    except Exception as error:
        OtpChallenge.objects.filter(
            email=normalized_email,
            role=role,
            used=False,
        ).update(used=True)
        _set_pending_session(request, email=normalized_email)
        logger.warning('OTP delivery failed (%s)', type(error).__name__)
        # The public response remains indistinguishable from an unknown account.
        return True, public_result

    _set_pending_session(
        request,
        email=normalized_email,
        role=role,
        challenge_id=challenge.pk,
    )
    return True, public_result


@transaction.atomic
@with_tenant_schema
def verify_login_code(
    email: str,
    role: str,
    submitted_code: str,
    *,
    challenge_id=None,
) -> tuple[bool, str]:
    """Provjeri kod: postoji, nije istekao, odgovara — zatim ga potroši.

    Status: ``verified`` | ``expired`` | ``invalid`` | ``missing``.
    """
    if not challenge_id or not role:
        check_password(submitted_code, DUMMY_OTP_HASH)
        return False, 'invalid'

    challenge = OtpChallenge.objects.select_for_update().filter(
        pk=challenge_id,
        email=_normalize_email(email),
        role=role,
        used=False,
    ).first()
    if challenge is None:
        return False, 'missing'

    if challenge.expires_at <= timezone.now():
        challenge.used = True
        challenge.save(update_fields=['used'])
        return False, 'expired'

    maximum_attempts = max(1, getattr(settings, 'OTP_MAX_ATTEMPTS', 5))
    if challenge.locked_at is not None or challenge.failed_attempts >= maximum_attempts:
        return False, 'locked'

    if not check_password(submitted_code, challenge.code):
        challenge.failed_attempts += 1
        update_fields = ['failed_attempts', 'updated_at']
        status = 'invalid'
        if challenge.failed_attempts >= maximum_attempts:
            challenge.locked_at = timezone.now()
            challenge.used = True
            update_fields.extend(['locked_at', 'used'])
            status = 'locked'
        challenge.save(update_fields=update_fields)
        return False, status

    user, membership = active_user_and_membership(email)
    if user is None or membership is None or membership.role != role:
        challenge.used = True
        challenge.save(update_fields=['used', 'updated_at'])
        return False, 'access_denied'

    challenge.used = True
    challenge.save(update_fields=['used', 'updated_at'])
    return True, 'verified'
