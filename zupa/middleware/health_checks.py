"""Health endpointi moraju raditi i prije razrješenja tenant sheme."""

from zupa import health


class HealthCheckMiddleware:
    ROUTES = {
        '/health/live/': health.live,
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        health_view = self.ROUTES.get(request.path)
        if health_view is not None:
            return health_view(request)
        return self.get_response(request)
