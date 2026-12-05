from unittest.mock import patch

from django_tenants.test.cases import TenantTestCase

from core.background_task_failures import record_background_task_failure
from core.models import BackgroundTaskFailure
from pastoral.models import Parish
from pastoral.tasks import send_public_submission_task
from ured.models import PublicSubmission


class BackgroundTaskFailureTests(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = 'Background failure test tenant'

    def setUp(self):
        self.parish = Parish.objects.create(
            slug='background-task-test',
            settings={
                'name': 'Testna župa',
                'city': 'Zagreb',
                'diocese': 'Testna biskupija',
                'pastor': 'Testni župnik',
                'email': 'ured@example.com',
            },
        )
        self.submission = PublicSubmission.objects.create(
            parish=self.parish,
            public_identifier='ps_failure_test',
            form_type='prijava-krsenje',
            person_name='Osobni podatak',
            phone='+385 91 000 0000',
            email='person@example.com',
            address='Privatna adresa 1',
            extra={
                'submittedAt': '2026-12-05T12:00:00+01:00',
                'displayFields': [
                    {'label': 'Ime', 'value': 'Osobni podatak'},
                ],
            },
        )

    def test_selected_task_records_only_redacted_safe_context(self):
        with patch(
            'pastoral.tasks.send_public_submission_email',
            side_effect=RuntimeError(
                'SMTP rejected person@example.com token=very-secret',
            ),
        ):
            result = send_public_submission_task.apply(
                task_id='task-email-failure',
                kwargs={
                    'submission_id': str(self.submission.pk),
                    'schema_name': self.tenant.schema_name,
                },
                throw=False,
            )

        self.assertTrue(result.failed())
        failure = BackgroundTaskFailure.objects.get(
            task_id='task-email-failure',
        )
        self.assertEqual(failure.task_name, 'pastoral.tasks.send_public_submission_task')
        self.assertEqual(failure.exception_type, 'RuntimeError')
        self.assertEqual(failure.attempt_count, 1)
        self.assertEqual(
            failure.safe_context,
            {'submission_id': str(self.submission.pk)},
        )
        self.assertIn('[email]', failure.error_message)
        self.assertIn('token=[redacted]', failure.error_message)
        self.assertNotIn('Osobni podatak', str(failure.safe_context))
        self.assertNotIn('very-secret', failure.error_message)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.notification_attempts, 1)
        self.assertIsNone(self.submission.notification_started_at)
        self.assertIsNone(self.submission.notification_sent_at)

    @patch('pastoral.tasks.send_public_submission_email')
    def test_successful_delivery_is_not_sent_twice(self, send_email):
        first = send_public_submission_task.apply(
            task_id='task-email-success-first',
            kwargs={
                'submission_id': str(self.submission.pk),
                'schema_name': self.tenant.schema_name,
            },
            throw=False,
        )
        second = send_public_submission_task.apply(
            task_id='task-email-success-second',
            kwargs={
                'submission_id': str(self.submission.pk),
                'schema_name': self.tenant.schema_name,
            },
            throw=False,
        )

        self.assertTrue(first.successful())
        self.assertEqual(first.result['delivery'], 'sent')
        self.assertTrue(second.successful())
        self.assertEqual(second.result['delivery'], 'already_sent')
        send_email.assert_called_once()
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.notification_attempts, 1)
        self.assertIsNotNone(self.submission.notification_sent_at)

    @patch(
        'pastoral.tasks.send_public_submission_email',
        side_effect=OSError('Privremeni SMTP prekid'),
    )
    def test_transient_failure_retries_but_writes_one_final_failure(self, send_email):
        result = send_public_submission_task.apply(
            task_id='task-email-transient-failure',
            kwargs={
                'submission_id': str(self.submission.pk),
                'schema_name': self.tenant.schema_name,
            },
            throw=False,
        )

        self.assertTrue(result.failed())
        self.assertEqual(send_email.call_count, 4)
        failure = BackgroundTaskFailure.objects.get(
            task_id='task-email-transient-failure',
        )
        self.assertEqual(failure.attempt_count, 4)
        self.assertEqual(
            BackgroundTaskFailure.objects.filter(
                task_id='task-email-transient-failure',
            ).count(),
            1,
        )
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.notification_attempts, 4)
        self.assertIsNone(self.submission.notification_started_at)
        self.assertIsNone(self.submission.notification_sent_at)

    def test_recording_same_task_id_is_idempotent(self):
        for attempt_count in (1, 3):
            record_background_task_failure(
                schema_name=self.tenant.schema_name,
                task_id='same-task-id',
                task_name='tests.important_task',
                exception=RuntimeError(f'Pokušaj {attempt_count}'),
                attempt_count=attempt_count,
                safe_context={'year': 2027},
            )

        self.assertEqual(
            BackgroundTaskFailure.objects.filter(task_id='same-task-id').count(),
            1,
        )
        failure = BackgroundTaskFailure.objects.get(task_id='same-task-id')
        self.assertEqual(failure.attempt_count, 3)
        self.assertEqual(failure.safe_context, {'year': 2027})

    def test_public_or_missing_schema_is_not_written(self):
        for schema_name in ('', 'public'):
            recorded = record_background_task_failure(
                schema_name=schema_name,
                task_id=f'no-tenant-{schema_name}',
                task_name='tests.task',
                exception=RuntimeError('Neuspjeh'),
                attempt_count=1,
            )
            self.assertIsNone(recorded)

        self.assertFalse(BackgroundTaskFailure.objects.exists())
