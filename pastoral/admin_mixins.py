"""Zajednički Django admin mixini za tehničku administraciju."""


TENANT_ADMIN_ROLES = frozenset({'zupnik', 'upravitelj'})


def tenant_admin_request_allowed(request) -> bool:
    user = getattr(request, 'user', None)
    membership = getattr(request, 'tenant_context', None)
    return bool(
        user
        and user.is_active
        and user.is_staff
        and membership
        and membership.role in TENANT_ADMIN_ROLES
    )


class ProtectedReferenceAdminMixin:
    """Šifrarnici i predlošci — bez brisanja; dostupno staffu župe."""

    def has_module_permission(self, request):
        return tenant_admin_request_allowed(request)

    def has_view_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)

    def has_add_permission(self, request):
        return tenant_admin_request_allowed(request)

    def has_change_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)

    def has_delete_permission(self, request, obj=None):
        return False


class ParishTechnicalAdminMixin:
    """Tehnički modeli — puna standardna administracija za aktivni staff."""

    def has_module_permission(self, request):
        return tenant_admin_request_allowed(request)

    def has_view_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)

    def has_add_permission(self, request):
        return tenant_admin_request_allowed(request)

    def has_change_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)

    def has_delete_permission(self, request, obj=None):
        return tenant_admin_request_allowed(request)
