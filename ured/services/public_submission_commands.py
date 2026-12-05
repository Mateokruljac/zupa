"""Domenske naredbe za životni ciklus javne prijave."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from core.business_audit import record_business_event
from core.workflows import perform_transition, workflow_definition
from pastoral.models import Parish
from ured.models import PublicSubmission
from ured.services.office_records import public_submission_field_defaults_from_legacy


NOTIFICATION_STATE_FIELDS = (
    'notification_task_id',
    'notification_attempts',
    'notification_started_at',
    'notification_sent_at',
)


def _check_actor(actor) -> None:
    """Anonimni portal i interni poslovi šalju ``None``; korisnik mora biti aktivan."""
    if actor is None:
        return
    if not getattr(actor, 'is_authenticated', False) or not getattr(
        actor,
        'is_active',
        False,
    ):
        raise PermissionDenied('Nemate ovlast za spremanje javne prijave.')
    if not (
        getattr(actor, 'is_staff', False)
        or getattr(actor, 'is_superuser', False)
        or getattr(actor, 'role', '') in {'zupnik', 'vikar', 'upravitelj'}
    ):
        raise PermissionDenied('Nemate ovlast za spremanje javne prijave.')


def _changed_fields(stored, submitted) -> list[str]:
    excluded = {
        'id', 'created_at', 'updated_at', 'status',
        *NOTIFICATION_STATE_FIELDS,
    }
    changed = []
    for field in submitted._meta.concrete_fields:
        if field.name in excluded:
            continue
        if getattr(stored, field.attname) != getattr(submitted, field.attname):
            changed.append(field.name)
    return changed


def _transition_for_target(instance, target_status: str, *, actor, source: str):
    definition = workflow_definition(instance)
    current_status = str(getattr(instance, definition.status_field))
    rule = next((
        transition
        for transition in definition.transitions
        if not transition.internal_only
        and current_status in transition.sources
        and transition.target == target_status
    ), None)
    if rule is None:
        raise ValidationError({
            definition.status_field: (
                f'Nema dopuštenog prijelaza iz „{current_status}” '
                f'u „{target_status}”.'
            ),
        })
    return perform_transition(
        instance,
        rule.action,
        actor=actor,
        metadata={'source': source, 'command': 'save_public_submission'},
    )


@transaction.atomic
def save_public_submission(
    submission: PublicSubmission,
    *,
    actor=None,
    source: str,
) -> PublicSubmission:
    """Validiraj, spremi i auditiraj prijavu iz portala, admina ili importa."""
    if not source:
        raise ValidationError('Izvor poslovne naredbe je obvezan.')
    _check_actor(actor)

    desired_status = str(
        submission.status or PublicSubmission.Status.SUBMITTED
    )
    if desired_status not in PublicSubmission.Status.values:
        raise ValidationError({'status': 'Nepoznat status javne prijave.'})

    is_create = submission._state.adding
    if is_create:
        Parish.objects.select_for_update().get(pk=submission.parish_id)
        source_status = ''
        changed_fields = [
            field.name
            for field in submission._meta.concrete_fields
            if field.name not in {'id', 'created_at', 'updated_at', 'status'}
        ]
        submission.status = PublicSubmission.Status.SUBMITTED
    else:
        stored = PublicSubmission.objects.select_for_update().get(pk=submission.pk)
        if stored.parish_id != submission.parish_id:
            raise ValidationError({
                'parish': 'Javnu prijavu nije moguće premjestiti u drugu župu.',
            })
        source_status = str(stored.status)
        changed_fields = _changed_fields(stored, submission)
        submission.status = stored.status
        for field_name in NOTIFICATION_STATE_FIELDS:
            setattr(submission, field_name, getattr(stored, field_name))

    status_changed = desired_status != str(submission.status)
    if not is_create and not changed_fields:
        if status_changed:
            transitioned = _transition_for_target(
                submission,
                desired_status,
                actor=actor,
                source=source,
            )
            submission.status = transitioned.status
        return submission

    submission.full_clean()
    submission.save()

    record_business_event(
        instance=submission,
        event_type=(
            'public_submission.create'
            if is_create
            else 'public_submission.update'
        ),
        actor=actor,
        channel=source,
        changed_fields=changed_fields,
        source_status=source_status,
        target_status=str(submission.status),
        metadata={
            'command': 'save_public_submission',
        },
    )

    if status_changed:
        transitioned = _transition_for_target(
            submission,
            desired_status,
            actor=actor,
            source=source,
        )
        submission.status = transitioned.status
    return submission


def create_public_submission_from_payload(
    *,
    parish: Parish,
    payload: dict,
    actor=None,
    source: str = 'public_portal',
) -> PublicSubmission:
    """Pretvori javni obrazac u ORM zapis i proslijedi ga istoj naredbi."""
    public_identifier = str(payload.get('id') or '').strip()
    if not public_identifier:
        raise ValidationError({'id': 'Identifikator javne prijave je obvezan.'})
    defaults = public_submission_field_defaults_from_legacy(payload)
    submission = PublicSubmission(
        parish=parish,
        public_identifier=public_identifier,
        **defaults,
    )
    return save_public_submission(
        submission,
        actor=actor,
        source=source,
    )


@transaction.atomic
def transition_public_submission(
    *,
    parish: Parish,
    public_identifier: str,
    action: str,
    actor=None,
    source: str,
) -> PublicSubmission:
    """Župno ograničena ulazna točka za sve statusne akcije prijave."""
    submission = PublicSubmission.objects.select_for_update().get(
        parish=parish,
        public_identifier=public_identifier,
    )
    return perform_transition(
        submission,
        action,
        actor=actor,
        metadata={'source': source, 'command': 'transition_public_submission'},
    )
