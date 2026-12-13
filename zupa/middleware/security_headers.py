"""Browser security headers that are safe for the current server-rendered UI."""

import uuid


REPORT_ONLY_CSP = '; '.join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
    "form-action 'self'",
))


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.correlation_id = uuid.uuid4()
        response = self.get_response(request)
        response.setdefault('Content-Security-Policy-Report-Only', REPORT_ONLY_CSP)
        response.setdefault(
            'Permissions-Policy',
            'camera=(), geolocation=(), microphone=(), payment=(), usb=()',
        )
        response.setdefault('Cross-Origin-Resource-Policy', 'same-origin')
        response.setdefault('X-Permitted-Cross-Domain-Policies', 'none')
        response['X-Request-ID'] = str(request.correlation_id)
        user = getattr(request, 'user', None)
        sensitive_path = request.path.startswith((
            '/admin/',
            '/api/',
            '/app/',
            '/login/',
            '/public/',
        ))
        if (
            sensitive_path
            or request.method not in {'GET', 'HEAD'}
            or getattr(user, 'is_authenticated', False)
        ):
            response['Cache-Control'] = 'private, no-store'
            response['Pragma'] = 'no-cache'
            response['Expires'] = '0'
        return response
