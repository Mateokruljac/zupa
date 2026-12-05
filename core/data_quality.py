"""Read-only, tenant-aware data quality checks.

Checks in this module only report business inconsistencies.  They must never
repair data and their findings must contain technical identifiers rather than
personal or business payloads.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import timedelta
from typing import Callable, Iterable

from django.apps import apps
from django.db import connection, transaction
from django.db.models import Count, F, Max, Q
from django.utils import timezone
from django_tenants.utils import schema_context

from core.models import OPEN_ENDED_VALID_TO, SCD2


@dataclass(frozen=True, order=True)
class DataQualityFinding:
    severity: str
    rule_code: str
    schema: str
    model: str
    object_id: str
    responsible_role: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


Rule = Callable[[str, int], Iterable[DataQualityFinding]]


def _finding(
    schema: str,
    *,
    rule_code: str,
    severity: str,
    model: str,
    object_id: object,
    responsible_role: str,
    message: str,
) -> DataQualityFinding:
    return DataQualityFinding(
        severity=severity,
        rule_code=rule_code,
        schema=schema,
        model=model,
        object_id=str(object_id),
        responsible_role=responsible_role,
        message=message,
    )


def check_multiple_current_scd2_rows(
    schema: str, _stuck_days: int
) -> Iterable[DataQualityFinding]:
    """Find more than one open SCD2 row without exposing its business key."""
    concrete_models = sorted(
        (
            model
            for model in apps.get_models()
            if not model._meta.abstract and issubclass(model, SCD2)
        ),
        key=lambda model: model._meta.label_lower,
    )
    for model in concrete_models:
        duplicate_keys = (
            model._default_manager.filter(date_to=OPEN_ENDED_VALID_TO)
            .exclude(unified_key='')
            .values('unified_key')
            .annotate(row_count=Count('pk'))
            .filter(row_count__gt=1)
            .order_by('unified_key')
        )
        for duplicate in duplicate_keys.iterator():
            row_ids = model._default_manager.filter(
                date_to=OPEN_ENDED_VALID_TO,
                unified_key=duplicate['unified_key'],
            ).order_by('pk').values_list('pk', flat=True)
            yield _finding(
                schema,
                rule_code='SCD2_MULTIPLE_CURRENT_ROWS',
                severity='error',
                model=model._meta.label_lower,
                object_id=','.join(str(row_id) for row_id in row_ids),
                responsible_role='technical_admin',
                message='Isti poslovni identitet ima više otvorenih SCD2 verzija.',
            )


def check_register_integrity(
    schema: str, _stuck_days: int
) -> Iterable[DataQualityFinding]:
    from isprave.models import GeneralRegisterEntry, RegisterBook, RegisterBookYear, RegisterEntry

    cross_parish = RegisterEntry.objects.filter(
        ~Q(parish_id=F('event__parish_id'))
        | ~Q(parish_id=F('register_book_year__register_book__parish_id'))
        | (
            Q(previous_entry_id__isnull=False)
            & ~Q(parish_id=F('previous_entry__parish_id'))
        )
    ).order_by('pk')
    for entry_id in cross_parish.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='REGISTER_ENTRY_CROSS_PARISH',
            severity='error',
            model='isprave.registerentry',
            object_id=entry_id,
            responsible_role='parish_office',
            message='Matični upis povezuje zapise koji ne pripadaju istoj župi.',
        )

    incomplete_entries = RegisterEntry.objects.filter(
        status__in=(RegisterEntry.Status.CONFIRMED, RegisterEntry.Status.LOCKED),
    ).filter(Q(entry_number__isnull=True) | Q(entry_date__isnull=True)).order_by('pk')
    for entry_id in incomplete_entries.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='REGISTER_ENTRY_INCOMPLETE_OFFICIAL',
            severity='error',
            model='isprave.registerentry',
            object_id=entry_id,
            responsible_role='parish_office',
            message='Potvrđeni ili zaključani matični upis nema broj ili datum upisa.',
        )

    for entry_id in GeneralRegisterEntry.objects.filter(
        template_version_id__isnull=True
    ).order_by('pk').values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='GENERAL_REGISTER_ENTRY_MISSING_TEMPLATE',
            severity='error',
            model='isprave.generalregisterentry',
            object_id=entry_id,
            responsible_role='parish_office',
            message='Opći matični zapis nije vezan uz verziju predloška.',
        )

    books_without_template = RegisterBook.objects.filter(
        status__in=(RegisterBook.Status.ACTIVE, RegisterBook.Status.LOCKED),
        template_version_id__isnull=True,
    ).order_by('pk')
    for book_id in books_without_template.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='REGISTER_BOOK_MISSING_TEMPLATE',
            severity='error',
            model='isprave.registerbook',
            object_id=book_id,
            responsible_role='parish_office',
            message='Aktivna ili zaključana matična knjiga nema verziju predloška.',
        )

    duplicate_numbers = (
        RegisterEntry.objects.filter(entry_number__isnull=False)
        .values('register_book_year_id', 'entry_number')
        .annotate(row_count=Count('pk'))
        .filter(row_count__gt=1)
        .order_by('register_book_year_id', 'entry_number')
    )
    for duplicate in duplicate_numbers.iterator():
        row_ids = RegisterEntry.objects.filter(
            register_book_year_id=duplicate['register_book_year_id'],
            entry_number=duplicate['entry_number'],
        ).order_by('pk').values_list('pk', flat=True)
        yield _finding(
            schema,
            rule_code='REGISTER_ENTRY_DUPLICATE_NUMBER',
            severity='error',
            model='isprave.registerentry',
            object_id=','.join(str(row_id) for row_id in row_ids),
            responsible_role='parish_office',
            message='Više matičnih upisa koristi isti broj u istoj godišnjoj knjizi.',
        )

    invalid_sequences = RegisterBookYear.objects.annotate(
        highest_entry_number=Max('entries__entry_number')
    ).filter(
        highest_entry_number__isnull=False,
        next_entry_number__lte=F('highest_entry_number'),
    ).order_by('pk')
    for year_id in invalid_sequences.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='REGISTER_BOOK_YEAR_INVALID_NEXT_NUMBER',
            severity='error',
            model='isprave.registerbookyear',
            object_id=year_id,
            responsible_role='parish_office',
            message='Sljedeći broj godišnje knjige nije veći od već korištenih brojeva.',
        )


def check_finance_integrity(
    schema: str, _stuck_days: int
) -> Iterable[DataQualityFinding]:
    from financije.models import Invoice

    invalid_amounts = Invoice.objects.filter(
        Q(total__lt=0)
        | Q(paid_amount__lt=0)
        | Q(paid_amount__gt=F('total'))
        | (Q(status='placen') & Q(paid_amount__lt=F('total')))
    ).order_by('pk')
    for invoice_id in invalid_amounts.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='INVOICE_PAYMENT_INCONSISTENT',
            severity='error',
            model='financije.invoice',
            object_id=invoice_id,
            responsible_role='finance',
            message='Iznosi plaćanja, ukupni iznos i status računa nisu usklađeni.',
        )


def check_public_submission_integrity(
    schema: str, stuck_days: int
) -> Iterable[DataQualityFinding]:
    from ured.models import PublicSubmission

    cross_parish = PublicSubmission.objects.filter(
        converted_event_id__isnull=False,
    ).exclude(parish_id=F('converted_event__parish_id')).order_by('pk')
    for submission_id in cross_parish.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='PUBLIC_SUBMISSION_CROSS_PARISH',
            severity='error',
            model='ured.publicsubmission',
            object_id=submission_id,
            responsible_role='parish_office',
            message='Javna prijava povezana je s događajem druge župe.',
        )

    stale_before = timezone.now() - timedelta(days=stuck_days)
    stuck = PublicSubmission.objects.filter(
        status=PublicSubmission.Status.UNDER_REVIEW,
        created_at__lt=stale_before,
    ).order_by('pk')
    for submission_id in stuck.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='PUBLIC_SUBMISSION_STUCK_UNDER_REVIEW',
            severity='warning',
            model='ured.publicsubmission',
            object_id=submission_id,
            responsible_role='parish_office',
            message=f'Javna prijava je u obradi dulje od {stuck_days} dana.',
        )


def check_membership_integrity(
    schema: str, _stuck_days: int
) -> Iterable[DataQualityFinding]:
    from pastoral.models import ParishMembership

    now = timezone.now()
    inactive_period = ParishMembership.objects.filter(
        status=ParishMembership.Status.ACTIVE,
    ).filter(Q(valid_from__gt=now) | Q(valid_until__lt=now)).order_by('pk')
    for membership_id in inactive_period.values_list('pk', flat=True).iterator():
        yield _finding(
            schema,
            rule_code='ACTIVE_MEMBERSHIP_OUTSIDE_VALIDITY',
            severity='warning',
            model='pastoral.parishmembership',
            object_id=membership_id,
            responsible_role='pastor_or_manager',
            message='Aktivno članstvo nalazi se izvan svojeg razdoblja valjanosti.',
        )


def check_liturgical_calendar_integrity(
    schema: str, _stuck_days: int
) -> Iterable[DataQualityFinding]:
    from liturgija.models import LiturgicalCalendarEntry

    daily_counts = LiturgicalCalendarEntry.objects.values('date').annotate(
        primary_count=Count('pk', filter=Q(is_primary=True)),
    )
    for row in daily_counts.filter(primary_count__gt=1).order_by('date').iterator():
        yield _finding(
            schema,
            rule_code='LITURGICAL_DATE_MULTIPLE_PRIMARY',
            severity='error',
            model='liturgija.liturgicalcalendarentry',
            object_id=row['date'].isoformat(),
            responsible_role='parish_office',
            message='Liturgijski datum ima više glavnih slavlja.',
        )
    for row in daily_counts.filter(primary_count=0).order_by('date').iterator():
        yield _finding(
            schema,
            rule_code='LITURGICAL_DATE_MISSING_PRIMARY',
            severity='warning',
            model='liturgija.liturgicalcalendarentry',
            object_id=row['date'].isoformat(),
            responsible_role='parish_office',
            message='Liturgijski datum nema označeno glavno slavlje.',
        )


RULES: tuple[Rule, ...] = (
    check_multiple_current_scd2_rows,
    check_register_integrity,
    check_finance_integrity,
    check_public_submission_integrity,
    check_membership_integrity,
    check_liturgical_calendar_integrity,
)


def run_checks_for_schema(
    schema: str,
    *,
    stuck_days: int = 14,
) -> list[DataQualityFinding]:
    """Run every check in a database-enforced read-only transaction."""
    findings: list[DataQualityFinding] = []
    with schema_context(schema), transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION READ ONLY')
        for rule in RULES:
            findings.extend(rule(schema, stuck_days))
    return sorted(findings)
