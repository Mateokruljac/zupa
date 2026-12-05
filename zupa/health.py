"""Minimalni liveness endpoint bez provjere vanjskih ovisnosti."""

from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods


@never_cache
@require_http_methods(['GET', 'HEAD'])
def live(request):
    """Potvrdi samo da Django proces može obraditi HTTP zahtjev."""
    response = JsonResponse({'status': 'ok'})
    response['Cache-Control'] = 'no-store, max-age=0'
    response['Pragma'] = 'no-cache'
    return response
