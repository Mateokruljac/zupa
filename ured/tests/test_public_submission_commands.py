"""Regresija zajedničke naredbe javnih prijava."""

import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase

from pastoral.models import Parish
from ured.models import PublicSubmission
from ured.page_actions_submissions import handle_public_submissions_action
from ured.services.public_submission_commands import save_public_submission


class PublicSubmissionCommandTests(SimpleTestCase):
    def _submission(self, *, status=PublicSubmission.Status.SUBMITTED):
        return PublicSubmission(
            parish_id=uuid.uuid4(),
            public_identifier='ps-command',
            form_type='prijava-krsenje',
            status=status,
            person_name='Ana Horvat',
            form_data={'ime': 'Ana'},
        )

    @patch('ured.services.public_submission_commands.record_business_event')
    @patch('ured.services.public_submission_commands.Parish.objects.select_for_update')
    def test_create_validates_saves_and_audits_in_one_command(
        self,
        select_parish,
        create_audit,
    ):
        submission = self._submission()
        actor = SimpleNamespace(
            is_authenticated=True,
            is_active=True,
            is_staff=True,
            is_superuser=False,
            role='zupnik',
        )

        with patch.object(submission, 'full_clean') as full_clean, patch.object(
            submission,
            'save',
        ) as save:
            result = save_public_submission.__wrapped__(
                submission,
                actor=actor,
                source='test_portal',
            )

        self.assertIs(result, submission)
        select_parish.return_value.get.assert_called_once_with(
            pk=submission.parish_id,
        )
        full_clean.assert_called_once_with()
        save.assert_called_once_with()
        create_audit.assert_called_once()
        audit_kwargs = create_audit.call_args.kwargs
        self.assertEqual(audit_kwargs['event_type'], 'public_submission.create')
        self.assertEqual(audit_kwargs['target_status'], 'nova')
        self.assertEqual(audit_kwargs['channel'], 'test_portal')
        self.assertEqual(
            audit_kwargs['metadata']['command'],
            'save_public_submission',
        )

    @patch('ured.services.public_submission_commands._transition_for_target')
    @patch('ured.services.public_submission_commands.PublicSubmission.objects.select_for_update')
    def test_status_change_uses_workflow_command_without_direct_save(
        self,
        select_submission,
        transition,
    ):
        stored = self._submission()
        stored._state.adding = False
        submitted = self._submission(status=PublicSubmission.Status.UNDER_REVIEW)
        submitted.pk = stored.pk
        submitted.parish_id = stored.parish_id
        submitted._state.adding = False
        select_submission.return_value.get.return_value = stored
        transition.return_value = SimpleNamespace(
            status=PublicSubmission.Status.UNDER_REVIEW,
        )

        with patch.object(submitted, 'save') as save:
            result = save_public_submission.__wrapped__(
                submitted,
                source='admin_import',
            )

        save.assert_not_called()
        transition.assert_called_once_with(
            submitted,
            PublicSubmission.Status.UNDER_REVIEW,
            actor=None,
            source='admin_import',
        )
        self.assertEqual(result.status, PublicSubmission.Status.UNDER_REVIEW)

    def test_inactive_authenticated_actor_is_rejected(self):
        actor = SimpleNamespace(
            is_authenticated=True,
            is_active=False,
            is_staff=True,
            is_superuser=False,
            role='zupnik',
        )

        with self.assertRaises(PermissionDenied):
            save_public_submission.__wrapped__(
                self._submission(),
                actor=actor,
                source='django_admin',
            )

    @patch('ured.services.public_submission_commands.record_business_event')
    @patch('ured.services.public_submission_commands.PublicSubmission.objects.select_for_update')
    def test_business_update_preserves_notification_delivery_state(
        self,
        select_submission,
        _create_audit,
    ):
        sent_at = datetime(2026, 12, 5, 12, 0)
        stored = self._submission()
        stored._state.adding = False
        stored.notification_task_id = 'delivery-task'
        stored.notification_attempts = 2
        stored.notification_sent_at = sent_at

        submitted = self._submission()
        submitted.pk = stored.pk
        submitted.parish_id = stored.parish_id
        submitted._state.adding = False
        submitted.person_name = 'Promijenjeno ime'
        select_submission.return_value.get.return_value = stored

        with patch.object(submitted, 'full_clean'), patch.object(
            submitted,
            'save',
        ) as save:
            save_public_submission.__wrapped__(
                submitted,
                source='django_admin',
            )

        save.assert_called_once_with()
        self.assertEqual(submitted.notification_task_id, 'delivery-task')
        self.assertEqual(submitted.notification_attempts, 2)
        self.assertEqual(submitted.notification_sent_at, sent_at)

    @patch('ured.page_actions_submissions.messages.success')
    @patch('ured.page_actions_submissions.transition_public_submission')
    def test_page_action_only_orchestrates_shared_transition_command(
        self,
        transition,
        success_message,
    ):
        actor = SimpleNamespace()
        request = SimpleNamespace(
            POST={'submission_id': 'ps-command'},
            user=actor,
        )
        parish_data = {
            'publicSubmissions': [{
                'id': 'ps-command',
                'status': PublicSubmission.Status.SUBMITTED,
            }],
        }
        data_service = MagicMock()
        transition.return_value = SimpleNamespace(
            status=PublicSubmission.Status.UNDER_REVIEW,
        )

        with patch('ured.page_actions_submissions.transaction.atomic') as atomic:
            atomic.return_value.__enter__.return_value = None
            atomic.return_value.__exit__.return_value = False
            handled = handle_public_submissions_action.__wrapped__(
                request,
                'javne-prijave',
                'start_submission_review',
                parish_data,
                data_service,
            )

        self.assertTrue(handled)
        transition.assert_called_once_with(
            parish=data_service.parish,
            public_identifier='ps-command',
            action='start_review',
            actor=actor,
            source='public_submissions_page',
        )
        self.assertEqual(
            parish_data['publicSubmissions'][0]['status'],
            PublicSubmission.Status.UNDER_REVIEW,
        )
        data_service.save.assert_not_called()
        success_message.assert_called_once()
