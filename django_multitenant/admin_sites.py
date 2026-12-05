from django.contrib.admin import AdminSite


class ControlPlaneAdminSite(AdminSite):
    """Public admin reserved for the single platform owner."""

    site_header = 'e-Župa — upravljanje tenantima'
    site_title = 'e-Župa control-plane'
    index_title = 'Tenanti i pretplate'
    site_url = None

    def each_context(self, request):
        context = super().each_context(request)
        context['is_control_plane_admin'] = True
        return context

    def has_permission(self, request):
        user = request.user
        return bool(
            user.is_authenticated
            and user.is_active
            and getattr(user, 'is_platform_owner', False)
        )


control_plane_admin_site = ControlPlaneAdminSite(name='control_plane_admin')
