"""URL-ovi public scheme: upravljanje tenantima, ne župni ured.

Župna aplikacija ide na domenu tenanta (`ROOT_URLCONF`).
"""
from django.conf import settings
from django.shortcuts import redirect
from django.urls import include, path

from django_multitenant.admin_sites import control_plane_admin_site
from zupa import error_views, health

handler400 = 'zupa.error_views.bad_request'
handler403 = 'zupa.error_views.permission_denied'
handler404 = 'zupa.error_views.page_not_found'
handler500 = 'zupa.error_views.server_error'


def public_index(request):
    return redirect('control_plane_admin:index')


urlpatterns = [
    path('health/live/', health.live, name='health_live'),
    path('', public_index),
    path('admin/', control_plane_admin_site.urls),
]

if settings.DEBUG:
    urlpatterns.append(path('__debug__/', include('debug_toolbar.urls')))
    urlpatterns.append(
        path(
            '__errors__/<int:status_code>/',
            error_views.error_preview,
            name='error_preview',
        )
    )
