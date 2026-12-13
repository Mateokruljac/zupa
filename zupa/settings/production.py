from .base import *
from django.core.exceptions import ImproperlyConfigured
import ssl
from urllib.parse import unquote, urlsplit

DEBUG = False
IS_PRODUCTION = True
TENANCY_LEGACY_FALLBACK_ENABLED = False
SECRET_KEY = environment.str('SECRET_KEY')
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith('django-insecure-'):
    raise ImproperlyConfigured('Production SECRET_KEY must be a strong secret.')

ALLOWED_HOSTS = [
    host.strip()
    for host in environment.list('ALLOWED_HOSTS')
    if host.strip()
]
if not ALLOWED_HOSTS or any(
    '*' in host or host.startswith('.') or '://' in host
    for host in ALLOWED_HOSTS
):
    raise ImproperlyConfigured('Set exact production hostnames in ALLOWED_HOSTS.')
CSRF_TRUSTED_ORIGINS = environment.list(
    'CSRF_TRUSTED_ORIGINS',
    default=[],
)
if any(
    not origin.startswith('https://') or '*' in origin
    for origin in CSRF_TRUSTED_ORIGINS
):
    raise ImproperlyConfigured(
        'CSRF_TRUSTED_ORIGINS must contain exact HTTPS origins.',
    )
if OTP_DELIVERY_OVERRIDE:
    raise ImproperlyConfigured('OTP_DELIVERY_OVERRIDE is forbidden in production.')

production_db_password = environment.str('DB_PASS')
if len(production_db_password) < 16 or production_db_password in {'password', 'zupa'}:
    raise ImproperlyConfigured('Use a strong production DB_PASS (at least 16 characters).')
DATABASES['default']['PASSWORD'] = production_db_password
database_sslmode = environment.str('DB_SSLMODE', default='verify-full')
if database_sslmode not in {'verify-ca', 'verify-full'}:
    raise ImproperlyConfigured(
        'Production DB_SSLMODE must verify the PostgreSQL certificate.',
    )
DATABASES['default']['OPTIONS']['sslmode'] = database_sslmode
database_sslrootcert = environment.str('DB_SSLROOTCERT', default='')
if database_sslrootcert:
    DATABASES['default']['OPTIONS']['sslrootcert'] = database_sslrootcert

REDIS_PASSWORD = environment.str('REDIS_PASSWORD')
if len(REDIS_PASSWORD) < 16 or REDIS_PASSWORD == 'password':
    raise ImproperlyConfigured(
        'Use a strong production REDIS_PASSWORD (at least 16 characters).',
    )


def _production_redis_url(name):
    value = environment.str(name)
    parsed = urlsplit(value)
    require_tls = environment.bool('REQUIRE_REDIS_TLS', default=True)
    allowed_schemes = {'rediss'} if require_tls else {'redis', 'rediss'}
    if parsed.scheme not in allowed_schemes or not parsed.hostname:
        expected = 'rediss://' if require_tls else 'redis:// or rediss://'
        raise ImproperlyConfigured(f'{name} must use {expected}.')
    if not parsed.password or unquote(parsed.password) != REDIS_PASSWORD:
        raise ImproperlyConfigured(f'{name} must use REDIS_PASSWORD.')
    return value


CACHE_URL = _production_redis_url('CACHE_URL')
CELERY_BROKER_URL = _production_redis_url('CELERY_BROKER_URL')
CELERY_RESULT_BACKEND = _production_redis_url('CELERY_RESULT_BACKEND')
CACHES = {'default': environment.cache('CACHE_URL')}
CACHES['default']['KEY_FUNCTION'] = 'django_tenants.cache.make_key'
CACHES['default']['REVERSE_KEY_FUNCTION'] = 'django_tenants.cache.reverse_key'
CACHES['default'].setdefault('OPTIONS', {}).setdefault(
    'CONNECTION_POOL_KWARGS',
    {},
)['ssl_cert_reqs'] = ssl.CERT_REQUIRED
CELERY_BROKER_USE_SSL = {'ssl_cert_reqs': ssl.CERT_REQUIRED}
CELERY_REDIS_BACKEND_USE_SSL = {'ssl_cert_reqs': ssl.CERT_REQUIRED}

STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = environment.str('MEDIA_URL', default='/media/')

SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_NAME = '__Host-sessionid'
SESSION_COOKIE_PATH = '/'
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_NAME = '__Host-csrftoken'
CSRF_COOKIE_PATH = '/'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'
USE_X_FORWARDED_HOST = False
if environment.bool('TRUST_X_FORWARDED_PROTO', default=False):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
else:
    SECURE_PROXY_SSL_HEADER = None
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = environment.int('SECURE_HSTS_SECONDS', default=31_536_000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = environment.bool(
    'SECURE_HSTS_INCLUDE_SUBDOMAINS',
    default=False,
)
SECURE_HSTS_PRELOAD = environment.bool('SECURE_HSTS_PRELOAD', default=False)

EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = environment.str('EMAIL_HOST')
EMAIL_PORT = environment.int('EMAIL_PORT', default=587)
EMAIL_USE_TLS = environment.bool('EMAIL_USE_TLS', default=True)
EMAIL_USE_SSL = environment.bool('EMAIL_USE_SSL', default=False)
if EMAIL_USE_TLS == EMAIL_USE_SSL:
    raise ImproperlyConfigured('Enable exactly one of EMAIL_USE_TLS or EMAIL_USE_SSL.')
EMAIL_HOST_USER = environment.str('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = environment.str('EMAIL_HOST_PASSWORD')
