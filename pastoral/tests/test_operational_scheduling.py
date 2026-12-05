"""Kompatibilni puni save ne smije zaobići scheduling pravila."""
from datetime import date, time
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from pastoral.services.operational_store import (
    _mass_schedule_signature,
    _scheduling_values_changed,
    _validate_mass_schedule_collection,
)


def _mass(identifier, location):
    return {
        'id': identifier,
        'day': 'Nedjelja',
        'time': '10:00',
        'durationMinutes': 60,
        'weekdays': [0],
        'location': location,
        'noMass': False,
    }


class OperationalSchedulingTests(SimpleTestCase):
    @patch(
        'pastoral.services.operational_store.reservation_conflicts_for_recurring_mass',
        return_value=[],
    )
    def test_full_save_rejects_two_masses_in_same_location(self, _reservation_mock):
        with self.assertRaises(ValidationError):
            _validate_mass_schedule_collection([
                _mass('first', 'Župna crkva'),
                _mass('second', 'Župna crkva'),
            ])

    @patch(
        'pastoral.services.operational_store.reservation_conflicts_for_recurring_mass',
        return_value=[],
    )
    def test_full_save_allows_informational_cross_location_overlap(
        self,
        _reservation_mock,
    ):
        _validate_mass_schedule_collection([
            _mass('first', 'Župna crkva'),
            _mass('second', 'Kapela'),
        ])

    def test_mass_schedule_signature_ignores_non_scheduling_notes(self):
        first = _mass('first', 'Župna crkva') | {'notes': 'stara napomena'}
        second = _mass('first', 'Župna crkva') | {'notes': 'nova napomena'}
        self.assertEqual(
            _mass_schedule_signature([first]),
            _mass_schedule_signature([second]),
        )

    def test_typed_save_only_reserves_when_scheduling_fields_change(self):
        event = SimpleNamespace(
            _meta=SimpleNamespace(label_lower='ured.parishcalendarevent'),
            event_date=date(2026, 12, 6),
            event_time=time(10, 0),
            end_time=time(11, 0),
            place='Dvorana',
            owner='Ivan',
        )
        defaults = {
            'event_date': event.event_date,
            'event_time': event.event_time,
            'end_time': event.end_time,
            'place': event.place,
            'owner': event.owner,
            'title': 'Promijenjen naslov',
        }
        self.assertFalse(_scheduling_values_changed(event, defaults))
        defaults['event_time'] = time(10, 30)
        self.assertTrue(_scheduling_values_changed(event, defaults))
