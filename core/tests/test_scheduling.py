"""Pravila zajedničkog indeksa termina bez pristupa bazi."""
from datetime import date, time
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils import timezone

from core.models import ScheduleReservation
from core.scheduling import (
    ResourceUse,
    _combined_level,
    normalize_resource_key,
    schedule_interval,
)
from core.scheduling_admin import SCHEDULING_FIELDS
from pastoral.services.resource_availability import (
    reserve_calendar_event,
    reserve_pastoral_visit,
)


class SchedulingPrimitiveTests(SimpleTestCase):
    def test_resource_key_is_case_accent_and_whitespace_insensitive(self):
        self.assertEqual(
            normalize_resource_key('  Župna   KAPELA '),
            'zupna kapela',
        )

    def test_timed_interval_is_half_open_and_uses_duration(self):
        starts_at, ends_at = schedule_interval(
            date(2026, 12, 6),
            time(10, 0),
            duration_minutes=75,
        )
        self.assertTrue(timezone.is_aware(starts_at))
        self.assertEqual((ends_at - starts_at).total_seconds(), 75 * 60)

    def test_date_only_record_is_an_informational_full_day_interval(self):
        starts_at, ends_at = schedule_interval(date(2026, 12, 6), None)
        self.assertEqual(starts_at.time(), time.min)
        self.assertEqual((ends_at - starts_at).days, 1)

    def test_explicit_end_must_be_after_start(self):
        with self.assertRaises(ValidationError):
            schedule_interval(
                date(2026, 12, 6),
                time(10, 0),
                end_time=time(9, 59),
            )

    def test_less_precise_side_determines_conflict_severity(self):
        self.assertEqual(
            _combined_level('hard', 'warning'),
            ScheduleReservation.ConflictLevel.WARNING,
        )
        self.assertEqual(
            _combined_level('hard', 'information'),
            ScheduleReservation.ConflictLevel.INFORMATION,
        )


class DomainSchedulingCoverageTests(SimpleTestCase):
    def test_all_supported_scheduled_models_are_protected_in_admin(self):
        self.assertTrue({
            'ured.parishcalendarevent',
            'zupa_vjernici.pastoralvisit',
            'sakramenti.sacramentalevent',
            'sakramenti.formationprogramyear',
            'liturgija.massscheduleslot',
        }.issubset(SCHEDULING_FIELDS))

    @patch('pastoral.services.resource_availability._reject_mass_location_conflicts')
    @patch('pastoral.services.resource_availability.reserve_resources')
    def test_calendar_separates_location_block_from_person_warning(
        self,
        reserve_mock,
        _mass_conflict_mock,
    ):
        reserve_mock.return_value = []
        reserve_calendar_event(
            event_id='event-1',
            title='Susret',
            event_date=date(2026, 12, 6),
            event_time=time(18, 0),
            end_time=time(19, 0),
            place='Župna dvorana',
            owner='vlč. Ivan',
        )

        resources = reserve_mock.call_args.kwargs['resources']
        self.assertEqual(
            resources,
            [
                ResourceUse('location', 'Župna dvorana', 'Župna dvorana', 'hard'),
                ResourceUse('person', 'vlč. Ivan', 'vlč. Ivan', 'warning'),
            ],
        )

    @patch('pastoral.services.resource_availability._reject_mass_location_conflicts')
    @patch('pastoral.services.resource_availability.reserve_resources')
    def test_visit_blocks_priest_but_keeps_address_informational(
        self,
        reserve_mock,
        _mass_conflict_mock,
    ):
        reserve_mock.return_value = []
        reserve_pastoral_visit(
            visit_id='visit-1',
            title='Bolesnički pohod',
            scheduled_on=date(2026, 12, 6),
            scheduled_time=time(9, 0),
            duration_minutes=30,
            address='Ilica 1',
            priest='vlč. Ivan',
        )

        resources = reserve_mock.call_args.kwargs['resources']
        self.assertEqual(resources[0].conflict_level, 'hard')
        self.assertEqual(resources[0].resource_type, 'person')
        self.assertEqual(resources[1].conflict_level, 'information')
        self.assertEqual(resources[1].resource_type, 'location')
