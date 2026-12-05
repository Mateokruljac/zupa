import smtplib

from celery import shared_task

from core.celery_tasks import TenantFailureLoggingTask
from pastoral.services.mail import send_public_submission_email


@shared_task(
    bind=True,
    base=TenantFailureLoggingTask,
    failure_context_keys=('submission_id',),
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    retry_kwargs={'max_retries': 3},
    soft_time_limit=60,
    time_limit=90,
)
def send_public_submission_task(
    self,
    submission_id: str,
    schema_name: str | None = None,
) -> dict:
    from django_multitenant.schema import run_in_tenant_schema
    from sakramenti.services.public_forms import public_submission_email_message
    from ured.services.public_submission_notifications import (
        claim_public_submission_notification,
        mark_public_submission_notification_sent,
        release_public_submission_notification_claim,
    )

    with run_in_tenant_schema(schema_name):
        task_id = str(self.request.id or '')
        submission, claim_status = claim_public_submission_notification(
            submission_id=submission_id,
            task_id=task_id,
        )
        if submission is None:
            return {'ok': True, 'delivery': claim_status}

        try:
            message = public_submission_email_message(submission)
            send_public_submission_email(
                to=message['recipient'],
                subject=message['subject'],
                template_base=message['template_base'],
                context=message['context'],
            )
        except Exception:
            release_public_submission_notification_claim(
                submission_id=submission_id,
                task_id=task_id,
            )
            raise

        mark_public_submission_notification_sent(
            submission_id=submission_id,
            task_id=task_id,
        )
        return {'ok': True, 'delivery': 'sent'}
