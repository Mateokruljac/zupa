from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path

from pastoral import views as pastoral_views
from zupa import error_views, health

handler400 = 'zupa.error_views.bad_request'
handler403 = 'zupa.error_views.permission_denied'
handler404 = 'zupa.error_views.page_not_found'
handler500 = 'zupa.error_views.server_error'

admin.site.site_header = 'Pastoral — tehnička administracija'
admin.site.site_title = 'Pastoral admin'
admin.site.index_title = 'Kontrola sustava i podatkovne jezgre'
admin.site.site_url = '/app/'

urlpatterns = [
    path('health/live/', health.live, name='health_live'),
    # Pregled — nadzorna ploča na /app/ (ispred pastoral shella).
    path('', include('pregled.urls')),
    # Domenske aplikacije — vlastiti namespace (financije:, liturgija:, …).
    # Moraju biti ispred pastoral catch-alla za /pages/<slug>/.
    path('pages/', include('zupa_vjernici.urls')),
    path('pages/', include('liturgija.urls')),
    path('pages/', include('sakramenti.urls')),
    path('pages/', include('financije.urls')),
    path('pages/', include('isprave.urls')),
    path('pages/', include('ured.urls')),
    # Pastoral shell: auth, API, catch-all pages, javni obrasci.
    path('', include('pastoral.urls')),
    path('i18n/', include('django.conf.urls.i18n')),
    path(
        'admin/login/',
        pastoral_views.admin_login_redirect_view,
        name='unified_admin_login',
    ),
    path('admin/', admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if settings.DEBUG:
    # Koristi staticfiles findere kako bi razvojni server poslužio i assets iz
    # pojedinih Django aplikacija, ne samo iz projektnog static direktorija.
    urlpatterns += staticfiles_urlpatterns()
    urlpatterns.append(path('__debug__/', include('debug_toolbar.urls')))
    urlpatterns.append(
        path(
            '__errors__/<int:status_code>/',
            error_views.error_preview,
            name='error_preview',
        )
    )
