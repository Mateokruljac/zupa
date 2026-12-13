"""Narrow commands for provisioning an active tenant membership."""

from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import OPEN_ENDED_VALID_TO
from core.workflows import perform_transition
from pastoral.models import ParishMembership


@transaction.atomic
def provision_active_membership(*, parish, user, role, actor=None):
    membership = ParishMembership.objects.filter(
        parish=parish,
        user=user,
        date_to=OPEN_ENDED_VALID_TO,
    ).first()
    if membership is None:
        return ParishMembership.objects.create(
            parish=parish,
            user=user,
            role=role,
            status=ParishMembership.Status.ACTIVE,
        ), True
    if membership.status == ParishMembership.Status.REVOKED:
        raise ValidationError('Opozvano članstvo ne može se ponovno aktivirati.')
    if membership.status == ParishMembership.Status.SUSPENDED:
        membership = perform_transition(
            membership,
            'reactivate',
            actor=actor,
            metadata={'command': 'membership.provision'},
        )
    membership.role = role
    membership.valid_until = None
    membership.save(update_fields=['role', 'valid_until', 'updated_at'])
    return membership, False
