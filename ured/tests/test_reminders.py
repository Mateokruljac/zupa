"""Regresijski testovi agregacije podsjetnika."""
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from pastoral.templatetags.pastoral_tags import reminder_link
from pastoral.services.permissions import NAV
from pastoral.views import REMOVED_PAGE_REDIRECTS
from ured.services.reminders import collect_reminders
from ured.services.kalendar import calendar_page_context


class ReminderAggregationTests(TestCase):
    def test_all_supported_sources_keep_their_stable_reminder_contract(self):
        today = date.today()
        yesterday = (today - timedelta(days=1)).isoformat()
        tomorrow = (today + timedelta(days=1)).isoformat()
        reminders = collect_reminders({
            'publicSubmissions': [{
                'id': 'submission1',
                'status': 'nova',
                'formType': 'krštenje',
                'submittedAt': yesterday,
            }],
            'tasks': [{
                'id': 'task1',
                'title': 'Nazvati obitelj',
                'due': yesterday,
                'done': False,
            }],
            'intentions': [{
                'id': 'intention1',
                'intentionFor': 'Za obitelj',
                'date': tomorrow,
                'massTime': '08:00',
                'stipend': 10,
                'paid': False,
            }],
            'families': [{
                'id': 'family1',
                'surname': 'Horvat',
                'address': 'Glavna 1',
                'status': 'aktivna',
                'contributions': [{
                    'year': today.year,
                    'category': 'lukno',
                    'luknoPaid': False,
                }],
            }],
            'visits': [{
                'id': 'visit1',
                'scheduled': tomorrow,
                'purpose': 'Blagoslov',
                'familyLabel': 'Horvat',
                'done': False,
            }],
            'baptisms': [{
                'id': 'baptism1',
                'baptismDate': tomorrow,
                'childName': 'Ana Horvat',
            }],
            'weddings': [{
                'id': 'wedding1',
                'weddingDate': tomorrow,
                'couple': 'Ana & Marko',
            }],
            'funerals': [{
                'id': 'funeral1',
                'funeralDate': tomorrow,
                'deceased': 'Ivan Horvat',
            }],
            'invoices': [{
                'id': 'invoice1',
                'number': 'U-1',
                'supplierName': 'Dobavljač',
                'dueDate': yesterday,
                'total': 100,
                'paidAmount': 25,
                'status': 'otvoren',
            }],
            'parishDebts': [{
                'id': 'debt1',
                'label': 'Obveza',
                'dueDate': tomorrow,
                'amount': 50,
                'paid': False,
            }],
        })

        reminders_by_id = {reminder['id']: reminder for reminder in reminders}
        self.assertEqual(
            set(reminders_by_id),
            {
                'sub_submission1',
                'task_task1',
                'nak_intention1',
                f'lukno_family1_{today.year}',
                'visit_fam_family1',
                'visit_visit1',
                'sac_baptisms_baptism1',
                'sac_weddings_wedding1',
                'fun_funeral1',
                'inv_invoice1',
                'debt_debt1',
            },
        )
        self.assertEqual(reminders_by_id['inv_invoice1']['sub'], '75.00 € za platiti')
        self.assertEqual(
            reminders_by_id['sac_baptisms_baptism1']['href'],
            'krsenja',
        )
        self.assertEqual(
            [reminder['priority'] for reminder in reminders],
            sorted(
                (reminder['priority'] for reminder in reminders),
                key={'visoka': 0, 'srednja': 1, 'niska': 2}.get,
            ),
        )

    def test_completed_paid_and_out_of_range_records_are_excluded(self):
        far_future = (date.today() + timedelta(days=30)).isoformat()
        reminders = collect_reminders({
            'publicSubmissions': [{'id': 'old', 'status': 'obrađena'}],
            'tasks': [{'id': 'done', 'done': True}],
            'intentions': [{'id': 'paid', 'stipend': 10, 'paid': True}],
            'visits': [{'id': 'far', 'scheduled': far_future, 'done': False}],
            'baptisms': [{'id': 'far', 'baptismDate': far_future}],
            'invoices': [{
                'id': 'outgoing',
                'direction': 'outgoing',
                'total': 100,
            }],
            'parishDebts': [{'id': 'paid', 'amount': 10, 'paid': True}],
        })

        self.assertEqual(reminders, [])


class ContributionReminderTests(TestCase):
    def test_non_lukno_payment_does_not_create_lukno_reminder(self):
        reminders = collect_reminders({
            'families': [{
                'id': 'fam1',
                'status': 'neaktivna',
                'contributions': [{
                    'year': date.today().year,
                    'category': 'obiteljski_dar',
                    'luknoAmount': 100,
                    'luknoPaid': False,
                }],
            }],
        })

        self.assertNotIn('lukno', {item['category'] for item in reminders})


class ReminderLinkTests(SimpleTestCase):
    def test_family_fragment_is_appended_after_reversing_page_slug(self):
        self.assertEqual(
            reminder_link('obitelji#family=fam4'),
            f"{reverse('pastoral:page', kwargs={'page': 'obitelji'})}#family=fam4",
        )

    def test_query_string_and_fragment_are_both_preserved(self):
        self.assertEqual(
            reminder_link('obitelji?year=2026#family=fam4'),
            f"{reverse('pastoral:page', kwargs={'page': 'obitelji'})}?year=2026#family=fam4",
        )


class CalendarReminderMergeTests(SimpleTestCase):
    def test_calendar_context_exposes_reminder_view_and_task_link(self):
        request = RequestFactory().get('/pages/kalendar/', {'view': 'reminders'})
        with (
            patch('ured.services.kalendar.get_month_days', return_value={}),
            patch('ured.services.kalendar.get_day', return_value={}),
        ):
            context = calendar_page_context({
                'tasks': [{
                    'id': 'task1', 'title': 'Nazvati obitelj',
                    'due': date.today().isoformat(), 'done': False,
                }],
            }, request)

        self.assertEqual(context['calendar_view'], 'reminders')
        self.assertEqual(context['reminder_count'], 1)
        self.assertIn('view=tasks', context['reminders'][0]['href'])

    def test_sidebar_has_one_combined_calendar_entry(self):
        navigation_links = {
            item.get('page'): item.get('label')
            for item in NAV if item.get('type') == 'link'
        }

        self.assertNotIn('podsjetnici', navigation_links)
        self.assertEqual(navigation_links['kalendar'], 'Kalendar i obveze')
        self.assertEqual(REMOVED_PAGE_REDIRECTS['podsjetnici'], 'kalendar')
