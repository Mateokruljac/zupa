"""Regresijski testovi analitike nadzorne ploče."""
from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase

from pregled.services.analytics import (
    _recent_month_starts,
    compute_cashbook_months,
    compute_stats,
)


class FixedDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 2, 15)


class RecentMonthTests(SimpleTestCase):
    def test_recent_months_cross_year_boundary_in_chronological_order(self):
        self.assertEqual(
            _recent_month_starts(4, today=date(2026, 2, 15)),
            [
                date(2025, 11, 1),
                date(2025, 12, 1),
                date(2026, 1, 1),
                date(2026, 2, 1),
            ],
        )

    @patch('pregled.services.analytics.date', FixedDate)
    def test_cashbook_months_keep_existing_ledger_and_direction_rules(self):
        rows = compute_cashbook_months({
            'cashbook': [
                {
                    'date': '2026-01-10',
                    'type': 'ulaz',
                    'amount': 100,
                },
                {
                    'date': '2026-01-11',
                    'type': 'izlaz',
                    'amount': 25,
                },
            ],
        }, months=2)

        self.assertEqual(rows[0]['in'], 100)
        self.assertEqual(rows[0]['out'], 25)
        self.assertEqual(rows[1]['in'], 0)

    @patch('pregled.services.analytics.date', FixedDate)
    def test_stats_keep_six_month_intention_counts(self):
        stats = compute_stats({
            'intentions': [
                {
                    'id': 'intention1',
                    'date': '2026-01-10',
                    'stipend': 10,
                    'paid': True,
                },
                {
                    'id': 'intention2',
                    'date': '2026-02-10',
                    'stipend': 20,
                    'paid': False,
                },
            ],
        })

        self.assertEqual(
            [row['count'] for row in stats['last6']],
            [0, 0, 0, 0, 1, 1],
        )
        self.assertEqual(stats['intentionsMonth'], 1)
        self.assertEqual(stats['stipendSum'], 20)
