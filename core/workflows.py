"""Eksplicitne poslovne naredbe za promjene statusa.

HTTP, stranice i Django admin koriste isti registar pravila. Funkcija
``perform_transition`` jedina je ulazna točka za postojeći zapis: zaključava
redak, ponovno provjerava stanje i ovlast, validira preduvjete, sprema promjenu
i u istoj transakciji piše audit događaj.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from django.apps import apps
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from pastoral.services.tenant_access import tenant_role_for_actor


@dataclass(frozen=True)
class TransitionRule:
    action: str
    label: str
    sources: frozenset[str]
    target: str
    roles: frozenset[str] = frozenset()
    required_fields: tuple[str, ...] = ()
    internal_only: bool = False
    irreversible: bool = False


@dataclass(frozen=True)
class WorkflowDefinition:
    model_label: str
    transitions: tuple[TransitionRule, ...]
    status_field: str = 'status'

    def rule(self, action: str) -> TransitionRule:
        for transition_rule in self.transitions:
            if transition_rule.action == action:
                return transition_rule
        raise ValidationError({'action': f'Nepoznata poslovna akcija: {action}.'})


ALL_PASTORAL_ROLES = frozenset({'zupnik', 'vikar', 'upravitelj'})
GOVERNANCE_ROLES = frozenset({'zupnik', 'upravitelj'})


def _rule(action, label, sources, target, *, roles=ALL_PASTORAL_ROLES,
          required=(), internal_only=False, irreversible=False):
    return TransitionRule(
        action=action,
        label=label,
        sources=frozenset(sources),
        target=target,
        roles=frozenset(roles),
        required_fields=tuple(required),
        internal_only=internal_only,
        irreversible=irreversible,
    )


# Matrica obuhvaća svaki model u projektu koji ima deklarirani poslovni status.
WORKFLOW_DEFINITIONS = {
    definition.model_label: definition
    for definition in (
        WorkflowDefinition('pastoral.parish', (
            _rule('activate', 'Aktiviraj', {'provisioning', 'suspended'}, 'active', roles=GOVERNANCE_ROLES, required=('slug',)),
            _rule('suspend', 'Suspendiraj', {'active'}, 'suspended', roles=GOVERNANCE_ROLES),
            _rule('start_offboarding', 'Pokreni zatvaranje', {'active', 'suspended'}, 'offboarding', roles=GOVERNANCE_ROLES),
            _rule('archive', 'Arhiviraj', {'offboarding'}, 'archived', roles=GOVERNANCE_ROLES, irreversible=True),
        ), status_field='lifecycle_status'),
        WorkflowDefinition('pastoral.parishmembership', (
            _rule('suspend', 'Suspendiraj', {'active'}, 'suspended', roles=GOVERNANCE_ROLES),
            _rule('reactivate', 'Ponovno aktiviraj', {'suspended'}, 'active', roles=GOVERNANCE_ROLES),
            _rule('revoke', 'Opozovi', {'active', 'suspended'}, 'revoked', roles=GOVERNANCE_ROLES, required=('revocation_reason',), irreversible=True),
        )),
        WorkflowDefinition('zupa_vjernici.person', (
            _rule('archive', 'Arhiviraj', {'active'}, 'archived', roles=GOVERNANCE_ROLES),
            _rule('restore', 'Vrati u aktivne', {'archived'}, 'active', roles=GOVERNANCE_ROLES),
            _rule('merge', 'Označi spojenom', {'active', 'archived'}, 'merged', roles=GOVERNANCE_ROLES, irreversible=True),
        )),
        WorkflowDefinition('zupa_vjernici.churchenrollment', (
            _rule('confirm', 'Potvrdi', {'unconfirmed'}, 'confirmed', required=('person', 'canonical_tradition', 'valid_from')),
        )),
        WorkflowDefinition('sakramenti.sacramentalevent', (
            _rule('confirm', 'Potvrdi', {'draft', 'legacy_imported'}, 'confirmed', required=('event_date', 'place_name')),
            _rule('lock', 'Zaključaj', {'confirmed'}, 'locked', roles=GOVERNANCE_ROLES, required=('event_date',)),
            _rule('cancel', 'Poništi', {'draft', 'confirmed', 'legacy_imported'}, 'cancelled'),
            _rule('reopen', 'Ponovno otvori', {'cancelled'}, 'draft'),
            _rule('mark_corrected', 'Evidentiraj ispravak', {'locked'}, 'corrected', roles=GOVERNANCE_ROLES, internal_only=True, irreversible=True),
        )),
        WorkflowDefinition('isprave.registertemplateversion', (
            _rule('publish', 'Objavi', {'draft'}, 'published', roles=GOVERNANCE_ROLES, required=('template', 'version_number')),
            _rule('retire', 'Povuci', {'published'}, 'retired', roles=GOVERNANCE_ROLES),
        )),
        WorkflowDefinition('isprave.registerbook', (
            _rule('activate', 'Aktiviraj', {'draft'}, 'active', required=('title', 'registry_type')),
            _rule('lock', 'Zaključaj', {'active'}, 'locked', roles=GOVERNANCE_ROLES, required=('template_version',)),
            _rule('archive', 'Arhiviraj', {'draft', 'active', 'locked'}, 'archived', roles=GOVERNANCE_ROLES),
            _rule('restore', 'Vrati u aktivne', {'archived'}, 'active', roles=GOVERNANCE_ROLES),
        )),
        WorkflowDefinition('isprave.registerbookyear', (
            _rule('lock', 'Zaključaj godinu', {'open'}, 'locked', roles=GOVERNANCE_ROLES),
            _rule('archive', 'Arhiviraj godinu', {'open', 'locked'}, 'archived', roles=GOVERNANCE_ROLES),
        )),
        WorkflowDefinition('isprave.registerentry', (
            _rule('confirm', 'Potvrdi', {'draft', 'legacy_imported'}, 'confirmed', required=('register_book_year', 'template_version', 'entry_number', 'entry_date')),
            _rule('lock', 'Zaključaj', {'confirmed'}, 'locked', roles=GOVERNANCE_ROLES),
            _rule('cancel', 'Poništi', {'draft', 'confirmed', 'legacy_imported'}, 'cancelled'),
            _rule('reopen', 'Ponovno otvori', {'cancelled'}, 'draft'),
            _rule('mark_corrected', 'Evidentiraj ispravak', {'locked'}, 'corrected', roles=GOVERNANCE_ROLES, internal_only=True, irreversible=True),
        )),
        WorkflowDefinition('ured.publicsubmission', (
            _rule('start_review', 'Preuzmi u obradu', {'nova'}, 'u_obradi'),
            _rule('convert', 'Uvezi u evidenciju', {'nova', 'u_obradi'}, 'preuzeto'),
            _rule('mark_duplicate', 'Označi duplikatom', {'nova', 'u_obradi'}, 'duplikat'),
            _rule('archive', 'Arhiviraj', {'nova', 'u_obradi'}, 'arhivirano'),
            _rule('reopen', 'Ponovno otvori', {'duplikat', 'arhivirano'}, 'nova'),
        )),
        WorkflowDefinition('liturgija.bulletinissue', (
            _rule('publish', 'Objavi', {'nacrt'}, 'izdan', required=('week_start', 'week_end', 'title', 'rendered_html')),
            _rule('withdraw', 'Povuci', {'izdan'}, 'povucen', roles=GOVERNANCE_ROLES),
            _rule('reopen', 'Vrati u nacrt', {'povucen'}, 'nacrt', roles=GOVERNANCE_ROLES),
        )),
    )
}


def workflow_definition(model_or_instance) -> WorkflowDefinition | None:
    model = model_or_instance if isinstance(model_or_instance, type) else type(model_or_instance)
    model_meta = getattr(model, '_meta', None)
    if model_meta is None:
        return None
    return WORKFLOW_DEFINITIONS.get(model_meta.label_lower)


def _field_value(instance, field_path: str):
    value = instance
    for part in field_path.split('__'):
        value = getattr(value, part, None)
        if value is None:
            break
    return value


def _actor_can_execute(actor, rule: TransitionRule) -> bool:
    if actor is None:  # pouzdani interni poziv (uvoz, sinkronizacija, migracija)
        return True
    if not getattr(actor, 'is_authenticated', False) or not getattr(actor, 'is_active', False):
        return False
    tenant_role = tenant_role_for_actor(actor)
    if not tenant_role:
        return False
    return not rule.roles or tenant_role in rule.roles


def available_transitions(instance, actor=None) -> tuple[TransitionRule, ...]:
    definition = workflow_definition(instance)
    if definition is None:
        return ()
    current_status = str(getattr(instance, definition.status_field))
    return tuple(
        rule for rule in definition.transitions
        if not rule.internal_only
        and current_status in rule.sources
        and _actor_can_execute(actor, rule)
        and not _missing_required_fields(instance, rule.required_fields)
    )


def available_transition_payloads(instance, actor=None) -> list[dict]:
    return [
        {
            'action': rule.action,
            'label': rule.label,
            'targetStatus': rule.target,
            'irreversible': rule.irreversible,
        }
        for rule in available_transitions(instance, actor=actor)
    ]


def _missing_required_fields(instance, required_fields: Iterable[str]) -> list[str]:
    return [
        field_name for field_name in required_fields
        if _field_value(instance, field_name) in (None, '', [], {}, ())
    ]


@transaction.atomic
def perform_transition(
    instance,
    action: str,
    *,
    actor=None,
    metadata: dict | None = None,
    field_changes: dict | None = None,
    allow_internal: bool = False,
    cascade_linked: bool = True,
):
    """Izvrši jednu statusnu naredbu i vrati zaključanu, osvježenu instancu."""
    from core.models import WorkflowAuditEvent

    definition = workflow_definition(instance)
    if definition is None:
        raise ValidationError('Model nema deklariran poslovni tijek statusa.')
    rule = definition.rule(action)
    if rule.internal_only and not allow_internal:
        raise ValidationError(
            'Ova promjena zahtijeva posebnu domensku naredbu koja stvara povezani zapis.'
        )
    if not _actor_can_execute(actor, rule):
        raise PermissionDenied('Nemate ovlast za ovu poslovnu akciju.')

    model = type(instance)
    locked = model._default_manager.select_for_update().get(pk=instance.pk)
    source_status = str(getattr(locked, definition.status_field))
    if source_status not in rule.sources:
        raise ValidationError({
            definition.status_field: (
                f'Akcija „{rule.label}” nije dopuštena iz statusa „{source_status}”.'
            ),
        })

    for field_name, field_value in (field_changes or {}).items():
        setattr(locked, field_name, field_value)
    missing_fields = _missing_required_fields(locked, rule.required_fields)
    if missing_fields:
        raise ValidationError({
            field_name: 'Polje je obvezno prije promjene statusa.'
            for field_name in missing_fields
        })

    setattr(locked, definition.status_field, rule.target)
    authenticated_actor = actor if getattr(actor, 'is_authenticated', False) else None
    update_fields = [definition.status_field, 'updated_at']
    if (
        definition.model_label == 'isprave.registertemplateversion'
        and action == 'publish'
    ):
        from django.utils import timezone

        locked.published_by = authenticated_actor
        locked.published_at = timezone.now()
        if locked.effective_from is None:
            locked.effective_from = timezone.localdate()
        update_fields.extend(('published_by', 'published_at', 'effective_from'))
    if hasattr(locked, 'updated_by'):
        locked.updated_by = authenticated_actor
        update_fields.append('updated_by')
    locked._workflow_transition_in_progress = True
    try:
        locked.save(update_fields=tuple(dict.fromkeys(update_fields)))
    finally:
        locked._workflow_transition_in_progress = False

    if cascade_linked:
        _cascade_linked_sacramental_status(
            locked,
            action,
            actor=actor,
            metadata=metadata,
        )
    _sync_reservation_for_transition(locked, action)

    WorkflowAuditEvent.objects.create(
        actor=authenticated_actor,
        model_label=definition.model_label,
        target_id=str(locked.pk),
        action=rule.action,
        source_status=source_status,
        target_status=rule.target,
        metadata=dict(metadata or {}),
    )
    setattr(instance, definition.status_field, rule.target)
    if hasattr(instance, 'updated_by'):
        instance.updated_by = authenticated_actor
    return locked


def _cascade_linked_sacramental_status(instance, action, *, actor, metadata):
    """Događaj i matični upis mijenjaju službeni status u istoj transakciji."""
    model_label = instance._meta.label_lower
    if model_label not in {
        'sakramenti.sacramentalevent',
        'isprave.registerentry',
    } or action not in {'confirm', 'lock', 'cancel', 'reopen'}:
        return

    if model_label == 'sakramenti.sacramentalevent':
        from isprave.models import RegisterEntry

        linked = RegisterEntry.objects.filter(event=instance).first()
    else:
        linked = instance.event
    if linked is None:
        return

    linked_definition = workflow_definition(linked)
    linked_status = str(getattr(linked, linked_definition.status_field))
    target_status = {
        'confirm': 'confirmed',
        'lock': 'locked',
        'cancel': 'cancelled',
        'reopen': 'draft',
    }[action]
    if linked_status == target_status:
        return

    linked_metadata = {
        **dict(metadata or {}),
        'source': 'linked_status_transition',
        'linked_from_model': model_label,
        'linked_from_id': str(instance.pk),
    }
    if action == 'lock' and linked_status in {'draft', 'legacy_imported'}:
        linked = perform_transition(
            linked,
            'confirm',
            actor=actor,
            metadata=linked_metadata,
            cascade_linked=False,
        )
        linked_status = 'confirmed'
    rule = linked_definition.rule(action)
    if linked_status not in rule.sources:
        raise ValidationError(
            f'Povezani zapis je u statusu „{linked_status}” i ne može pratiti akciju '
            f'„{rule.label}”.'
        )
    perform_transition(
        linked,
        action,
        actor=actor,
        metadata=linked_metadata,
        cascade_linked=False,
    )


def _sync_reservation_for_transition(instance, action):
    if instance._meta.label_lower != 'sakramenti.sacramentalevent':
        return
    if action in {'cancel', 'mark_corrected'}:
        from core.scheduling import release_resources

        release_resources(
            source_model='sakramenti.sacramentalevent',
            source_id=str(instance.pk),
        )
    elif action == 'reopen':
        from pastoral.services.resource_availability import reserve_sacramental_event

        reserve_sacramental_event(instance, confirm_warnings=True)
