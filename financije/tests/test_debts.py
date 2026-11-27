"""Regresijski testovi sastavljanja financijskih potraživanja."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from django.test import RequestFactory

from financije.services.debts import (
    collect_debts,
    collect_payables,
    collect_receivables,
    debts_page_context,
)
from financije.services.debt_mutations import mark_debt_paid
from financije.page_actions import handle_finance_action


class ContributionReceivableTests(TestCase):
    def test_explicit_zero_lukno_does_not_become_default_debt(self):
        receivables = collect_receivables({
            'luknoDefaultAmount': 150,
            'families': [{
                'id': 'fam1',
                'contributions': [{
                    'year': 2026,
                    'category': 'lukno',
                    'luknoAmount': 0,
                    'luknoPaid': False,
                }],
            }],
        })

        self.assertEqual(receivables, [])

    def test_all_business_sources_keep_their_stable_row_contract(self):
        data = {
            'families': [{
                'id': 'family1',
                'surname': 'Horvat',
                'address': 'Glavna 1',
                'contributions': [{
                    'year': 2026,
                    'category': 'lukno',
                    'luknoAmount': 100,
                    'luknoPaid': False,
                }],
            }],
            'intentions': [{
                'id': 'intention1',
                'date': '2026-01-02',
                'massTime': '08:00',
                'intentionFor': 'Za obitelj',
                'stipend': 10,
                'paid': False,
            }],
            'weddings': [{
                'id': 'wedding1',
                'couple': 'Ana & Marko',
                'weddingDate': '2026-02-03',
                'stipend': 20,
                'stipendPaid': False,
            }],
            'funerals': [{
                'id': 'funeral1',
                'deceased': 'Ivan Horvat',
                'funeralDate': '2026-03-04',
                'stipend': 30,
                'stipendPaid': False,
            }],
            'baptisms': [{
                'id': 'baptism1',
                'childName': 'Marta Horvat',
                'baptismDate': '2026-04-05',
                'stipend': 40,
                'stipendPaid': False,
            }],
            'firstCommunion': [{
                'id': 'communion1',
                'year': 2026,
                'groupName': 'Prva pričest 2026',
                'ceremonyDate': '2026-05-06',
                'groupFee': 50,
                'groupFeePaid': False,
            }],
            'confirmations': [{
                'id': 'confirmation1',
                'year': 2026,
                'ceremonyDate': '2026-06-07',
                'candidates': [{}, {}],
                'groupFee': 60,
                'groupFeePaid': False,
            }],
            'parishDebts': [{
                'id': 'manual1',
                'year': 2026,
                'amount': 70,
                'label': 'Ručna stavka',
                'paid': False,
            }],
        }

        receivables = {
            row['id']: row for row in collect_receivables(data)
        }
        payables = {row['id']: row for row in collect_payables(data)}

        self.assertEqual(
            set(receivables),
            {
                'lukno_family1_2026',
                'nakana_intention1',
                'vjencanje_wedding1',
                'pogreb_funeral1',
                'krsenje_baptism1',
                'pricest_communion1',
                'krizma_confirmation1',
                'misc_manual1',
            },
        )
        self.assertEqual(receivables['nakana_intention1']['link_page'], 'nakane')
        self.assertEqual(
            receivables['krizma_confirmation1']['sublabel'],
            '2 kandidata',
        )
        self.assertEqual(payables['pay_manual1']['direction'], 'payable')


class DebtAggregationTests(TestCase):
    @patch('financije.services.debts.collect_payables')
    @patch('financije.services.debts.collect_receivables')
    def test_requested_direction_does_not_build_the_other_ledger(
        self,
        collect_receivables_mock,
        collect_payables_mock,
    ):
        collect_receivables_mock.return_value = [{'id': 'receivable'}]

        rows = collect_debts({}, direction='receivable')

        self.assertEqual(rows, [{'id': 'receivable'}])
        collect_receivables_mock.assert_called_once_with({}, only_unpaid=True)
        collect_payables_mock.assert_not_called()

    @patch('financije.services.debts.collect_payables')
    @patch('financije.services.debts.collect_receivables')
    def test_page_context_builds_each_ledger_once(
        self,
        collect_receivables_mock,
        collect_payables_mock,
    ):
        collect_receivables_mock.return_value = [
            {
                'id': 'open-receivable',
                'year': 2026,
                'category': 'lukno',
                'direction': 'receivable',
                'amount': 100,
                'paid': False,
            },
            {
                'id': 'paid-receivable',
                'year': 2026,
                'category': 'lukno',
                'direction': 'receivable',
                'amount': 50,
                'paid': True,
            },
        ]
        collect_payables_mock.return_value = [
            {
                'id': 'open-payable',
                'year': 2026,
                'category': 'ostalo',
                'direction': 'payable',
                'amount': 25,
                'paid': False,
            },
        ]
        request = RequestFactory().get('/pages/dugovanja/')

        context = debts_page_context({}, request)

        collect_receivables_mock.assert_called_once_with({}, only_unpaid=False)
        collect_payables_mock.assert_called_once_with({}, only_unpaid=False)
        self.assertEqual(context['debts_receivable_count'], 1)
        self.assertEqual(context['debts_payable_count'], 1)
        self.assertEqual(
            [row['id'] for row in context['debts_rows']],
            ['open-receivable'],
        )


class MarkDebtPaidTests(TestCase):
    def test_each_source_updates_its_existing_payment_contract(self):
        source_cases = (
            (
                {'families': [{
                    'id': 'f1',
                    'contributions': [{'year': 2026, 'category': 'lukno'}],
                }]},
                {'type': 'contribution', 'familyId': 'f1', 'year': 2026},
                'luknoPaid',
            ),
            (
                {'intentions': [{'id': 'i1'}]},
                {'type': 'intention', 'id': 'i1'},
                'paid',
            ),
            (
                {'baptisms': [{'id': 'b1'}]},
                {'type': 'baptisms', 'id': 'b1'},
                'stipendPaid',
            ),
            (
                {'firstCommunion': [{'id': 'fc1'}]},
                {'type': 'firstCommunion', 'id': 'fc1'},
                'groupFeePaid',
            ),
            (
                {'parishDebts': [{'id': 'pd1'}]},
                {'type': 'parishDebts', 'id': 'pd1'},
                'paid',
            ),
        )

        for data, source, paid_field in source_cases:
            with self.subTest(source_type=source['type']):
                self.assertTrue(mark_debt_paid(data, source))
                collection = (
                    data['families'][0]['contributions']
                    if source['type'] == 'contribution'
                    else data[
                        'intentions'
                        if source['type'] == 'intention'
                        else source['type']
                    ]
                )
                self.assertTrue(collection[0][paid_field])

    def test_missing_and_unknown_sources_are_not_claimed(self):
        self.assertFalse(mark_debt_paid({}, {}))
        self.assertFalse(mark_debt_paid({}, {'type': 'unknown'}))
        self.assertFalse(mark_debt_paid(
            {'weddings': []},
            {'type': 'weddings', 'id': 'missing'},
        ))


class FinancePageActionDispatcherTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().post('/pages/racuni/', {})
        self.parish_data_service = SimpleNamespace()

    def test_unknown_or_wrong_page_action_is_not_claimed(self):
        self.assertFalse(handle_finance_action(
            self.request,
            'racuni',
            'unknown',
            {},
            self.parish_data_service,
        ))
        self.assertFalse(handle_finance_action(
            self.request,
            'blagajna',
            'add_invoice',
            {},
            self.parish_data_service,
        ))

    @patch('financije.page_actions._add_invoice_action')
    def test_page_scoped_action_is_dispatched(self, action_handler):
        parish_data = {'invoices': []}

        handled = handle_finance_action(
            self.request,
            'racuni',
            'add_invoice',
            parish_data,
            self.parish_data_service,
        )

        self.assertTrue(handled)
        action_handler.assert_called_once_with(
            self.request,
            parish_data,
            self.parish_data_service,
        )

    @patch('financije.page_actions._mark_debt_paid_action')
    def test_legacy_mark_paid_action_remains_page_independent(
        self,
        action_handler,
    ):
        parish_data = {'parishDebts': []}

        handled = handle_finance_action(
            self.request,
            'unrelated-page',
            'mark_debt_paid',
            parish_data,
            self.parish_data_service,
        )

        self.assertTrue(handled)
        action_handler.assert_called_once_with(
            self.request,
            parish_data,
            self.parish_data_service,
        )
