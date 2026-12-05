"""Pravila za nepromjenjive povijesne i audit modele u adminu."""


class ReadOnlyHistoryAdminMixin:
    """Onemogući mutacije i import, ali zadrži pregled i export povijesti."""

    read_only_history = False

    def get_readonly_fields(self, request, obj=None):
        if self.read_only_history:
            return tuple(field.name for field in self.model._meta.fields)
        return super().get_readonly_fields(request, obj)

    def has_add_permission(self, request):
        if self.read_only_history:
            return False
        return super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        if self.read_only_history:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if self.read_only_history:
            return False
        return super().has_delete_permission(request, obj)

    def has_import_permission(self, request):
        if self.read_only_history:
            return False
        return super().has_import_permission(request)
