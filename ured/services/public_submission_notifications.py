"""Kratke transakcijske granice za idempotentnu e-mail obavijest prijave."""
from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ured.models import PublicSubmission


NOTIFICATION_CLAIM_TTL = timedelta(minutes=10)


@transaction.atomic
def claim_public_submission_notification(
    *,
    submission_id,
    task_id: str,
) -> tuple[PublicSubmission | None, str]:
    """Rezervira slanje bez držanja DB transakcije tijekom SMTP poziva."""
    submission = (
        PublicSubmission.objects
        .select_for_update()
        .select_related('parish')
        .get(pk=submission_id)
    )
    if submission.notification_sent_at:
        return None, 'already_sent'

    claim_is_fresh = (
        submission.notification_started_at
        and submission.notification_started_at
        >= timezone.now() - NOTIFICATION_CLAIM_TTL
    )
    if (
        claim_is_fresh
        and submission.notification_task_id
        and submission.notification_task_id != task_id
    ):
        return None, 'already_processing'

    submission.notification_task_id = task_id
    submission.notification_started_at = timezone.now()
    submission.notification_attempts += 1
    submission.save(update_fields=[
        'notification_task_id',
        'notification_started_at',
        'notification_attempts',
        'updated_at',
    ])
    return submission, 'claimed'


@transaction.atomic
def mark_public_submission_notification_sent(*, submission_id, task_id: str) -> bool:
    """Označi uspjeh samo ako zapis još pripada ovom tasku."""
    updated = PublicSubmission.objects.filter(
        pk=submission_id,
        notification_task_id=task_id,
        notification_sent_at__isnull=True,
    ).update(
        notification_sent_at=timezone.now(),
        notification_started_at=None,
        updated_at=timezone.now(),
    )
    return updated == 1


@transaction.atomic
def release_public_submission_notification_claim(*, submission_id, task_id: str) -> None:
    """Dopusti kontrolirani retry nakon neuspjelog pokušaja."""
    PublicSubmission.objects.filter(
        pk=submission_id,
        notification_task_id=task_id,
        notification_sent_at__isnull=True,
    ).update(
        notification_started_at=None,
        updated_at=timezone.now(),
    )
