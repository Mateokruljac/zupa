"""Fail-closed resolution of a user's access to the active tenant schema."""

from django.db.models import Q
from django.utils import timezone

from django_multitenant.models import User
from pastoral.models import Parish, ParishMembership


def active_parish():
    """Return the tenant parish only when the schema has one unambiguous owner."""
    parishes = list(
        Parish.objects.filter(
            lifecycle_status=Parish.LifecycleStatus.ACTIVE,
        ).order_by('pk')[:2]
    )
    return parishes[0] if len(parishes) == 1 else None


def active_membership_for_user(user):
    """Resolve one currently valid membership or deny ambiguous/missing access."""
    if user is None or not getattr(user, 'is_active', False):
        return None

    moment = timezone.now()
    memberships = list(
        ParishMembership.objects.select_related('parish')
        .filter(
            user=user,
            status=ParishMembership.Status.ACTIVE,
            valid_from__lte=moment,
            parish__lifecycle_status=Parish.LifecycleStatus.ACTIVE,
        )
        .filter(Q(valid_until__isnull=True) | Q(valid_until__gte=moment))
        .order_by('pk')[:2]
    )
    return memberships[0] if len(memberships) == 1 else None


def active_user_and_membership(email: str):
    """Resolve an active shared identity and its membership in this schema."""
    user = User.objects.filter(
        email__iexact=email.strip(),
        is_active=True,
    ).first()
    if user is None:
        return None, None
    membership = active_membership_for_user(user)
    if membership is None:
        return None, None
    return user, membership


def tenant_role_for_actor(actor) -> str:
    """Return the role from this tenant, never from a shared User.role field."""
    if actor is None or not getattr(actor, 'is_active', False):
        return ''
    if hasattr(actor, '_meta'):
        membership = active_membership_for_user(actor)
        return membership.role if membership is not None else ''
    # Lightweight stand-ins are used by unit tests and trusted internal callers.
    return getattr(actor, 'role', '')

