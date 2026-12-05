"""POST akcije za javne prijave."""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from pastoral.services.api_action_handlers.shared import normalize_parish_data
from ured.api_actions import import_public_submission
from sakramenti.services.baptism_records import synchronize_baptism_record
from django_multitenant.schema import with_tenant_schema
from ured.models import PublicSubmission
from ured.services.public_submission_commands import transition_public_submission

if TYPE_CHECKING:
    from pastoral.services.data import ParishDataService


@with_tenant_schema
def handle_public_submissions_action(
    request,
    page_slug: str,
    action_name: str,
    parish_data: dict,
    parish_data_service: ParishDataService,
) -> bool:
    if action_name == 'import_submission' and page_slug == 'javne-prijave':
        submission_id = request.POST.get('submission_id', '')
        public_submission = next(
            (
                submission
                for submission in parish_data.get('publicSubmissions', [])
                if submission.get('id') == submission_id
            ),
            None,
        )
        if not public_submission:
            messages.error(request, 'Prijava nije pronađena.')
            return True
        if public_submission.get('status') not in {'nova', 'u_obradi'}:
            messages.error(
                request,
                'Samo novu prijavu ili prijavu u obradi moguće je uvesti u evidenciju.',
            )
            return True
        if not public_submission.get('consentGranted'):
            messages.error(
                request,
                'Prijavu nije moguće uvesti jer privola nije evidentirana.',
            )
            return True
        try:
            selected_year = int(
                request.POST.get('year') or date.today().year
            )
        except (TypeError, ValueError):
            messages.error(request, 'Godina upisa nije ispravna.')
            return True
        normalize_parish_data(parish_data)
        operation_result = import_public_submission(
            parish_data,
            {'submission': public_submission, 'year': selected_year},
        )
        if operation_result.get('ok'):
            try:
                with transaction.atomic():
                    submission_row = transition_public_submission(
                        parish=parish_data_service.parish,
                        public_identifier=submission_id,
                        action='convert',
                        actor=request.user,
                        source='public_submission_import',
                    )
                    public_submission['status'] = submission_row.status
                    parish_data_service.save(parish_data)
                    if public_submission.get('type') in {
                        'krstenje', 'prijava-krsenje',
                    } or public_submission.get('formType') in {
                        'krstenje', 'prijava-krsenje',
                    }:
                        newest_baptism = parish_data.get('baptisms', [])[-1]
                        synchronize_baptism_record(
                            parish_data_service.parish,
                            newest_baptism,
                            actor=request.user,
                        )
            except (PublicSubmission.DoesNotExist, ValidationError, PermissionDenied) as error:
                messages.error(request, str(error))
                return True
            messages.success(request, 'Prijava uvezena u evidenciju.')
        else:
            messages.error(request, 'Uvoz nije uspio.')
        return True

    if (
        action_name in {
            'start_submission_review',
            'mark_submission_imported',
            'archive_submission',
            'mark_submission_duplicate',
            'reopen_submission',
        }
        and page_slug == 'javne-prijave'
    ):
        submission_id = request.POST.get('submission_id', '')
        public_submission = next(
            (
                submission
                for submission in parish_data.get('publicSubmissions', [])
                if submission.get('id') == submission_id
            ),
            None,
        )
        if public_submission:
            transition_actions = {
                'start_submission_review': 'start_review',
                'mark_submission_imported': 'convert',
                'archive_submission': 'archive',
                'mark_submission_duplicate': 'mark_duplicate',
                'reopen_submission': 'reopen',
            }
            try:
                with transaction.atomic():
                    submission_row = transition_public_submission(
                        parish=parish_data_service.parish,
                        public_identifier=submission_id,
                        action=transition_actions[action_name],
                        actor=request.user,
                        source='public_submissions_page',
                    )
                    public_submission['status'] = submission_row.status
            except (PublicSubmission.DoesNotExist, ValidationError, PermissionDenied) as error:
                messages.error(request, str(error))
                return True
            status_messages = {
                'start_submission_review': 'Prijava je preuzeta u obradu.',
                'mark_submission_imported': 'Prijava je označena kao preuzeta.',
                'archive_submission': 'Prijava je arhivirana bez uvoza.',
                'mark_submission_duplicate': 'Prijava je označena kao duplikat.',
                'reopen_submission': 'Prijava je vraćena među nove.',
            }
            messages.success(request, status_messages[action_name])
        return True

    return False
