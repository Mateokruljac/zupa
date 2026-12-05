"""Run read-only data quality checks for one or all tenant schemas."""
from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from django_tenants.utils import get_public_schema_name, schema_context

from core.data_quality import DataQualityFinding, run_checks_for_schema
from django_multitenant.models import Tenant


class Command(BaseCommand):
    help = (
        'Read-only provjera ključnih poslovnih invarijanti u jednoj ili svim '
        'tenant shemama; ne mijenja niti automatski popravlja podatke.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--schema',
            help='Provjeri samo navedenu tenant shemu (public nije dopušten).',
        )
        parser.add_argument(
            '--stuck-days',
            type=int,
            default=14,
            help='Broj dana nakon kojeg je prijava u obradi upozorenje (zadano: 14).',
        )
        parser.add_argument(
            '--format',
            choices=('text', 'json'),
            default='text',
            help='Format izlaza (zadano: text).',
        )

    def handle(self, *args, **options):
        if options['stuck_days'] < 1:
            raise CommandError('--stuck-days mora biti pozitivan cijeli broj.')

        schemas = self._tenant_schemas(options.get('schema'))
        findings: list[DataQualityFinding] = []
        checked_schemas: list[str] = []
        for schema in schemas:
            checked_schemas.append(schema)
            try:
                findings.extend(
                    run_checks_for_schema(schema, stuck_days=options['stuck_days'])
                )
            except DatabaseError:
                findings.append(DataQualityFinding(
                    severity='error',
                    rule_code='CHECK_EXECUTION_FAILED',
                    schema=schema,
                    model='',
                    object_id='',
                    responsible_role='technical_admin',
                    message='Provjere za tenant nisu dovršene zbog pogreške baze.',
                ))

        findings.sort()
        if options['format'] == 'json':
            self.stdout.write(json.dumps({
                'checked_schemas': checked_schemas,
                'findings': [finding.as_dict() for finding in findings],
                'summary': self._summary(findings),
            }, ensure_ascii=False, sort_keys=True))
        else:
            self._write_text(checked_schemas, findings)

        error_count = sum(finding.severity == 'error' for finding in findings)
        if error_count:
            raise CommandError(
                f'Pronađeno je {error_count} ozbiljnih problema s integritetom podataka.'
            )

    def _tenant_schemas(self, selected_schema: str | None) -> list[str]:
        public_schema = get_public_schema_name()
        if selected_schema == public_schema:
            raise CommandError('Public schema nije tenant i ne može se provjeravati.')
        with schema_context(public_schema):
            available = list(
                Tenant.objects.exclude(schema_name=public_schema)
                .order_by('schema_name')
                .values_list('schema_name', flat=True)
            )
        if selected_schema:
            if selected_schema not in available:
                raise CommandError(f'Tenant schema "{selected_schema}" ne postoji.')
            return [selected_schema]
        return available

    @staticmethod
    def _summary(findings: list[DataQualityFinding]) -> dict[str, int]:
        return {
            'errors': sum(finding.severity == 'error' for finding in findings),
            'warnings': sum(finding.severity == 'warning' for finding in findings),
            'total': len(findings),
        }

    def _write_text(
        self,
        checked_schemas: list[str],
        findings: list[DataQualityFinding],
    ) -> None:
        for finding in findings:
            model_and_object = ':'.join(
                part for part in (finding.model, finding.object_id) if part
            ) or '-'
            self.stdout.write(
                f'[{finding.severity.upper()}] {finding.schema} '
                f'{finding.rule_code} {model_and_object} '
                f'owner={finding.responsible_role} - {finding.message}'
            )
        summary = self._summary(findings)
        self.stdout.write(
            'Provjereno shema: '
            f'{len(checked_schemas)}; nalazi: {summary["total"]} '
            f'(errors={summary["errors"]}, warnings={summary["warnings"]}).'
        )
