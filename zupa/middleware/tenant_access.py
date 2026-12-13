"""Bind every authenticated tenant request to an active parish membership."""

from django.contrib.auth import logout
from django.core.exceptions import PermissionDenied
from django.db import connection
from django_tenants.utils import get_public_schema_name

from pastoral.services.tenant_access import (
    active_membership_for_user,
    active_parish,
)


TENANT_ADMIN_ROLES = frozenset({'zupnik', 'upravitelj'})


class TenantAccessMiddleware:
    """Prevent a shared user/session from crossing tenant boundaries."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.parish = None
        request.tenant_context = None

        if connection.schema_name == get_public_schema_name():
            return self.get_response(request)

        request.parish = active_parish()
        if not request.user.is_authenticated:
            return self.get_response(request)

        membership = active_membership_for_user(request.user)
        if membership is None:
            # A session issued on another hostname must not remain usable here.
            logout(request)
            if request.path.startswith(('/login/', '/public/')):
                return self.get_response(request)
            raise PermissionDenied('Aktivno članstvo u ovoj župi nije pronađeno.')

        request.tenant_context = membership
        request.parish = membership.parish
        if request.path.startswith('/admin/') and membership.role not in TENANT_ADMIN_ROLES:
            raise PermissionDenied('Ova uloga nema pristup tehničkoj administraciji.')
        return self.get_response(request)

