from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from ured.page_actions_calendar import _event_conflicts, handle_calendar_action
from ured.page_actions_councils import handle_council_action


class CalendarActionDispatcherTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/kalendar/', {})
        self.data_service = SimpleNamespace()

    def test_conflicts_require_same_date_time_and_place(self):
        events = [{
            'id': 'event-1',
            'date': '2026-11-27',
            'time': '18:00',
            'place': 'Dvorana',
        }]

        self.assertTrue(_event_conflicts(
            events, '', '2026-11-27', '18:00', 'dvorana'
        ))
        self.assertFalse(_event_conflicts(
            events, 'event-1', '2026-11-27', '18:00', 'Dvorana'
        ))
        self.assertFalse(_event_conflicts(
            events, '', '2026-11-27', '', 'Dvorana'
        ))

    def test_other_page_and_unknown_action_are_not_claimed(self):
        dispatch = handle_calendar_action.__wrapped__

        self.assertFalse(dispatch(
            self.request, 'vijeca', 'add_event', {}, self.data_service
        ))
        self.assertFalse(dispatch(
            self.request, 'kalendar', 'unknown', {}, self.data_service
        ))

    @patch('ured.page_actions_calendar._add_calendar_event')
    def test_known_action_is_dispatched(self, handler):
        parish_data = {'events': []}

        handled = handle_calendar_action.__wrapped__(
            self.request,
            'kalendar',
            'add_event',
            parish_data,
            self.data_service,
        )

        self.assertTrue(handled)
        handler.assert_called_once_with(
            self.request, parish_data, self.data_service
        )


class CouncilActionDispatcherTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/vijeca/', {})
        self.data_service = SimpleNamespace()

    def test_other_page_and_unknown_action_are_not_claimed(self):
        dispatch = handle_council_action.__wrapped__

        self.assertFalse(dispatch(
            self.request,
            'kalendar',
            'add_council_member',
            {},
            self.data_service,
        ))
        self.assertFalse(dispatch(
            self.request, 'vijeca', 'unknown', {}, self.data_service
        ))

    @patch('ured.page_actions_councils._add_council_member_action')
    def test_known_action_is_dispatched(self, handler):
        parish_data = {'pastoralCouncil': {}}

        handled = handle_council_action.__wrapped__(
            self.request,
            'vijeca',
            'add_council_member',
            parish_data,
            self.data_service,
        )

        self.assertTrue(handled)
        handler.assert_called_once_with(
            self.request, parish_data, self.data_service
        )
