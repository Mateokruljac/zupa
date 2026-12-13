"""Server-enforced idle and absolute lifetimes for authenticated sessions."""

import time

from django.conf import settings
from django.contrib.auth import logout


ISSUED_AT_KEY = '_security_issued_at'
LAST_SEEN_KEY = '_security_last_seen'


def _timestamp(value):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


class SessionSecurityMiddleware:
    """Expire sessions independently of the browser cookie lifetime."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        now = int(time.time())
        was_authenticated = bool(
            getattr(getattr(request, 'user', None), 'is_authenticated', False)
        )
        expired = was_authenticated and self._is_expired(request, now)
        if expired:
            logout(request)

        response = self.get_response(request)

        if (
            not expired
            and getattr(getattr(request, 'user', None), 'is_authenticated', False)
        ):
            self._touch(request, now)
        return response

    @staticmethod
    def _is_expired(request, now: int) -> bool:
        issued_at = _timestamp(request.session.get(ISSUED_AT_KEY))
        last_seen = _timestamp(request.session.get(LAST_SEEN_KEY))
        absolute_timeout = max(
            1,
            int(getattr(settings, 'SESSION_ABSOLUTE_TIMEOUT_SECONDS', 8 * 60 * 60)),
        )
        idle_timeout = max(
            1,
            int(getattr(settings, 'SESSION_IDLE_TIMEOUT_SECONDS', 30 * 60)),
        )
        # Future timestamps indicate corrupt or attacker-controlled session state.
        if issued_at is not None and (issued_at > now or now - issued_at >= absolute_timeout):
            return True
        if last_seen is not None and (last_seen > now or now - last_seen >= idle_timeout):
            return True
        return False

    @staticmethod
    def _touch(request, now: int):
        issued_at = _timestamp(request.session.get(ISSUED_AT_KEY))
        if issued_at is None:
            request.session[ISSUED_AT_KEY] = now
        last_seen = _timestamp(request.session.get(LAST_SEEN_KEY))
        touch_interval = max(
            1,
            int(getattr(settings, 'SESSION_TOUCH_INTERVAL_SECONDS', 60)),
        )
        if last_seen is None or now - last_seen >= touch_interval:
            request.session[LAST_SEEN_KEY] = now
