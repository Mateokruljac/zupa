"""Admin zaštita: poslovni termini uređuju se kroz provjerene domenske forme."""


SCHEDULING_FIELDS = {
    # Izvedeni zapisi moraju ostati isključivo pod kontrolom scheduling servisa.
    'core.schedulingresource': (),
    'core.schedulereservation': (),
    'ured.parishcalendarevent': ('event_date', 'event_time', 'end_time', 'place', 'owner'),
    'zupa_vjernici.pastoralvisit': (
        'scheduled_on', 'scheduled_time', 'duration_minutes', 'address', 'priest',
    ),
    'sakramenti.sacramentalevent': (
        'event_date', 'event_time', 'duration_minutes', 'place_name',
        'minister', 'minister_name',
    ),
    'sakramenti.formationprogramyear': (
        'ceremony_date', 'celebrant_name',
    ),
    'liturgija.massscheduleslot': (
        'mass_time', 'duration_minutes', 'weekdays', 'location',
        'valid_from', 'valid_until', 'no_mass',
    ),
}


class SchedulingAdminMixin:
    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        for field_name in SCHEDULING_FIELDS.get(self.model._meta.label_lower, ()):
            if field_name not in readonly:
                readonly.append(field_name)
        return tuple(readonly)

    def has_import_permission(self, request):
        if self.model._meta.label_lower in SCHEDULING_FIELDS:
            return False
        return super().has_import_permission(request)
