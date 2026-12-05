"""Ponovno upotrebljivi filtri tehničke administracije."""

from django.contrib import admin
from django.db import models
from django.utils.translation import gettext_lazy as _


class DateRangeFieldListFilter(admin.FieldListFilter):
    """Standardni admin filter s eksplicitnim početnim i završnim datumom."""

    template = 'admin/date_range_filter.html'

    def __init__(self, field, request, params, model, model_admin, field_path):
        date_lookup = '__date' if isinstance(field, models.DateTimeField) else ''
        self.lookup_kwarg_since = f'{field_path}{date_lookup}__gte'
        self.lookup_kwarg_until = f'{field_path}{date_lookup}__lte'
        expected = {self.lookup_kwarg_since, self.lookup_kwarg_until}
        self.lookup_val_since = request.GET.get(self.lookup_kwarg_since, '')
        self.lookup_val_until = request.GET.get(self.lookup_kwarg_until, '')
        self.other_parameters = tuple(
            (key, value)
            for key, values in request.GET.lists()
            if key not in expected and key != 'p'
            for value in values
        )
        super().__init__(field, request, params, model, model_admin, field_path)

    def expected_parameters(self):
        return [self.lookup_kwarg_since, self.lookup_kwarg_until]

    def has_output(self):
        return True

    def choices(self, changelist):
        yield {
            'selected': not self.lookup_val_since and not self.lookup_val_until,
            'query_string': changelist.get_query_string(
                remove=self.expected_parameters(),
            ),
            'display': _('Poništi raspon'),
        }
