"""Preklapanja ponavljajućih misa i konkretnih rezervacija."""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from django.utils import timezone

from liturgija.services.schedule_conflicts import (
    recurring_mass_conflicts,
    reservation_conflicts_for_recurring_mass,
)


def _slot(**overrides):
    slot = {
        'id': 'existing',
        'day': 'Nedjelja',
        'time': '10:00',
        'durationMinutes': 60,
        'weekdays': [0],
        'location': 'Župna crkva',
        'validFrom': '',
        'validUntil': '',
        'noMass': False,
    }
    slot.update(overrides)
    return slot


class RecurringMassConflictTests(SimpleTestCase):
    def test_same_location_overlapping_interval_is_blocked(self):
        conflicts = recurring_mass_conflicts(
            _slot(id='candidate', time='10:30'),
            [_slot()],
        )
        self.assertEqual([item['level'] for item in conflicts], ['hard'])

    def test_different_location_overlap_is_informational(self):
        conflicts = recurring_mass_conflicts(
            _slot(id='candidate', location='Kapela'),
            [_slot()],
        )
        self.assertEqual([item['level'] for item in conflicts], ['information'])

    def test_adjacent_half_open_intervals_do_not_conflict(self):
        conflicts = recurring_mass_conflicts(
            _slot(id='candidate', time='11:00'),
            [_slot()],
        )
        self.assertEqual(conflicts, [])

    def test_disjoint_weekdays_or_validity_periods_do_not_conflict(self):
        candidate = _slot(
            id='candidate',
            weekdays=[1],
            validFrom='2026-01-01',
            validUntil='2026-06-30',
        )
        existing = _slot(
            weekdays=[0],
            validFrom='2026-07-01',
            validUntil='2026-12-31',
        )
        self.assertEqual(recurring_mass_conflicts(candidate, [existing]), [])

    def test_longer_duration_detects_overlap_after_first_hour(self):
        conflicts = recurring_mass_conflicts(
            _slot(id='candidate', time='11:30'),
            [_slot(durationMinutes=120)],
        )
        self.assertEqual([item['level'] for item in conflicts], ['hard'])


class RecurringMassReservationTests(SimpleTestCase):
    def _reservation(self, *, starts_at, ends_at, level):
        return SimpleNamespace(
            starts_at=starts_at,
            ends_at=ends_at,
            conflict_level=level,
            source_model='ured.parishcalendarevent',
            source_id='event-1',
            title='Župni događaj',
            resource=SimpleNamespace(label='Župna crkva'),
        )

    def _mock_reservations(self, rows):
        queryset = MagicMock()
        queryset.select_related.return_value = rows
        return patch(
            'liturgija.services.schedule_conflicts.ScheduleReservation.objects.filter',
            return_value=queryset,
        )

    def test_date_only_reservation_is_reported_but_does_not_block(self):
        starts_at = timezone.make_aware(datetime(2026, 12, 6, 0, 0))
        row = self._reservation(
            starts_at=starts_at,
            ends_at=starts_at + timedelta(days=1),
            level='information',
        )
        with self._mock_reservations([row]):
            conflicts = reservation_conflicts_for_recurring_mass(
                _slot(id='candidate'),
            )
        self.assertEqual([item['level'] for item in conflicts], ['information'])

    def test_precise_location_reservation_blocks_recurring_mass(self):
        starts_at = timezone.make_aware(datetime(2026, 12, 6, 10, 30))
        row = self._reservation(
            starts_at=starts_at,
            ends_at=starts_at + timedelta(minutes=30),
            level='hard',
        )
        with self._mock_reservations([row]):
            conflicts = reservation_conflicts_for_recurring_mass(
                _slot(id='candidate'),
            )
        self.assertEqual([item['level'] for item in conflicts], ['hard'])
