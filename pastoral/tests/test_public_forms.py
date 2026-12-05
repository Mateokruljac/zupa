"""Regresijski testovi pohrane javnih prijava prije slanja obavijesti."""
from unittest import TestCase
from unittest.mock import MagicMock, patch

from pastoral.view_modules.public_forms import _store_public_submission
from sakramenti.services.public_forms import dispatch_public_submission_email


class PublicSubmissionStorageTests(TestCase):
    """Javni obrazac mora koristiti istu naredbu kao admin i import."""

    @patch(
        'pastoral.view_modules.public_forms.create_public_submission_from_payload'
    )
    def test_submission_is_stored_through_domain_command(self, command):
        parish_data_service = MagicMock()
        submission = {'id': 'new'}

        stored = _store_public_submission(parish_data_service, submission)

        command.assert_called_once_with(
            parish=parish_data_service.parish,
            payload=submission,
            source='public_portal',
        )
        self.assertIs(stored, command.return_value)

    @patch('sakramenti.services.public_forms.send_public_submission_task.delay')
    def test_email_task_receives_only_submission_id_and_schema(self, delay):
        delay.return_value.id = 'queued-task-id'
        submission = MagicMock(pk='7ca805e4-bfd9-4bf8-a275-89ea43cc6010')

        queued, result = dispatch_public_submission_email(submission)

        self.assertTrue(queued)
        self.assertTrue(result['queued'])
        delay.assert_called_once()
        task_kwargs = delay.call_args.kwargs
        self.assertEqual(
            task_kwargs['submission_id'],
            '7ca805e4-bfd9-4bf8-a275-89ea43cc6010',
        )
        self.assertIn('schema_name', task_kwargs)
        self.assertEqual(set(task_kwargs), {'submission_id', 'schema_name'})
