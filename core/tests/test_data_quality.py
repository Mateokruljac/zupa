import io
import json
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django_tenants.test.cases import TenantTestCase

from core.data_quality import DataQualityFinding, run_checks_for_schema


def finding(*, severity='warning'):
    return DataQualityFinding(
        severity=severity,
        rule_code='TEST_RULE',
        schema='tenant_a',
        model='app.model',
        object_id='technical-id',
        responsible_role='technical_admin',
        message='Sanitizirani opis nalaza.',
    )


class CheckTenantIntegrityCommandTests(SimpleTestCase):
    @patch(
        'core.management.commands.check_tenant_integrity.Command._tenant_schemas',
        return_value=['tenant_a'],
    )
    @patch(
        'core.management.commands.check_tenant_integrity.run_checks_for_schema',
        return_value=[],
    )
    def test_clean_run_reports_summary_and_succeeds(self, run_checks, _schemas):
        stdout = io.StringIO()

        call_command('check_tenant_integrity', stdout=stdout)

        run_checks.assert_called_once_with('tenant_a', stuck_days=14)
        self.assertIn('Provjereno shema: 1; nalazi: 0', stdout.getvalue())

    @patch(
        'core.management.commands.check_tenant_integrity.Command._tenant_schemas',
        return_value=['tenant_a'],
    )
    @patch(
        'core.management.commands.check_tenant_integrity.run_checks_for_schema',
        return_value=[finding()],
    )
    def test_warning_is_reported_but_does_not_fail(self, _run_checks, _schemas):
        stdout = io.StringIO()

        call_command('check_tenant_integrity', stdout=stdout)

        output = stdout.getvalue()
        self.assertIn('[WARNING] tenant_a TEST_RULE', output)
        self.assertIn('owner=technical_admin', output)

    @patch(
        'core.management.commands.check_tenant_integrity.Command._tenant_schemas',
        return_value=['tenant_a'],
    )
    @patch(
        'core.management.commands.check_tenant_integrity.run_checks_for_schema',
        return_value=[finding(severity='error')],
    )
    def test_error_finding_returns_failed_command(self, _run_checks, _schemas):
        stdout = io.StringIO()

        with self.assertRaises(CommandError):
            call_command('check_tenant_integrity', stdout=stdout)

        self.assertIn('errors=1', stdout.getvalue())

    @patch(
        'core.management.commands.check_tenant_integrity.Command._tenant_schemas',
        return_value=['tenant_a'],
    )
    @patch(
        'core.management.commands.check_tenant_integrity.run_checks_for_schema',
        return_value=[finding()],
    )
    def test_json_output_is_machine_readable(self, _run_checks, _schemas):
        stdout = io.StringIO()

        call_command('check_tenant_integrity', format='json', stdout=stdout)

        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload['checked_schemas'], ['tenant_a'])
        self.assertEqual(payload['summary'], {'errors': 0, 'warnings': 1, 'total': 1})
        self.assertEqual(payload['findings'][0]['object_id'], 'technical-id')

    def test_stuck_days_must_be_positive(self):
        with self.assertRaisesMessage(CommandError, 'pozitivan cijeli broj'):
            call_command('check_tenant_integrity', stuck_days=0)


class DataQualityRuleQueryTests(TenantTestCase):
    """Exercise every rule against a fully migrated PostgreSQL tenant schema."""

    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Data quality test tenant'

    def test_all_rules_accept_an_empty_tenant_schema(self):
        self.assertEqual(run_checks_for_schema(self.tenant.schema_name), [])
