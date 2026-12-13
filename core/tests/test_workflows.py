from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from django.apps import apps
from django.test import SimpleTestCase

from core.workflows import (
    WORKFLOW_DEFINITIONS,
    available_transitions,
    perform_transition,
    workflow_definition,
)
from django_multitenant.models import User
from isprave.models import RegisterBook, RegisterTemplate, RegisterTemplateVersion
from liturgija.models import BulletinIssue
from sakramenti.models import SacramentalEvent
from ured.models import PublicSubmission


def actor(role, *, staff=False):
    return SimpleNamespace(
        role=role,
        is_authenticated=True,
        is_active=True,
        is_staff=staff,
        is_superuser=False,
    )


class WorkflowMatrixTests(SimpleTestCase):
    def test_every_project_business_status_model_is_in_the_matrix(self):
        status_models = {
            model._meta.label_lower
            for model in apps.get_models()
            if any(
                field.name in {'status', 'lifecycle_status'} and field.choices
                for field in model._meta.fields
            )
        }
        self.assertEqual(
            set(WORKFLOW_DEFINITIONS),
            status_models,
        )

    def test_required_fields_hide_publish_until_issue_is_complete(self):
        issue = BulletinIssue(
            status=BulletinIssue.Status.DRAFT,
            week_start=date(2026, 12, 7),
            week_end=date(2026, 12, 13),
            title='Listić',
            rendered_html='',
        )
        self.assertEqual(available_transitions(issue, actor('vikar')), ())
        issue.rendered_html = '<p>Listić</p>'
        self.assertEqual(
            [rule.action for rule in available_transitions(issue, actor('vikar'))],
            ['publish'],
        )

    def test_governance_transition_is_not_offered_to_vicar(self):
        book = RegisterBook(
            status=RegisterBook.Status.ACTIVE,
            template_version=RegisterTemplateVersion(),
        )
        self.assertNotIn(
            'lock',
            [rule.action for rule in available_transitions(book, actor('vikar'))],
        )
        self.assertIn(
            'lock',
            [rule.action for rule in available_transitions(book, actor('zupnik'))],
        )

    def test_locked_record_has_no_direct_correction_action(self):
        event = SacramentalEvent(status=SacramentalEvent.Status.LOCKED)
        self.assertEqual(available_transitions(event, actor('zupnik')), ())

    def test_public_submission_uses_the_statuses_persisted_by_the_ui(self):
        submission = PublicSubmission(status=PublicSubmission.Status.SUBMITTED)
        self.assertEqual(
            [rule.action for rule in available_transitions(submission, actor('vikar'))],
            ['start_review', 'convert', 'mark_duplicate', 'archive'],
        )

    def test_model_lookup_is_declarative(self):
        definition = workflow_definition(SacramentalEvent)
        self.assertEqual(definition.status_field, 'status')
        self.assertEqual(definition.rule('confirm').target, 'confirmed')

    def test_command_changes_status_and_writes_audit_as_one_operation(self):
        issue_id = uuid.uuid4()
        issue = BulletinIssue(
            id=issue_id,
            status=BulletinIssue.Status.DRAFT,
            week_start=date(2026, 12, 7),
            week_end=date(2026, 12, 13),
            title='Listić',
            rendered_html='<p>Listić</p>',
        )
        transition_actor = actor('vikar')
        selected = BulletinIssue.objects.select_for_update()
        with patch.object(
            type(selected),
            'get',
            return_value=issue,
        ), patch.object(BulletinIssue, 'save') as save, patch(
            'core.models.WorkflowAuditEvent.objects.create'
        ) as create_audit:
            changed = perform_transition.__wrapped__(
                issue,
                'publish',
                actor=transition_actor,
            )

        self.assertIs(changed, issue)
        self.assertEqual(issue.status, BulletinIssue.Status.PUBLISHED)
        save.assert_called_once()
        create_audit.assert_called_once_with(
            actor=transition_actor,
            model_label='liturgija.bulletinissue',
            target_id=str(issue_id),
            action='publish',
            source_status=BulletinIssue.Status.DRAFT,
            target_status=BulletinIssue.Status.PUBLISHED,
            metadata={},
        )

    def test_publishing_template_stamps_exact_version_metadata(self):
        transition_actor = User(
            email='zupnik@example.test',
            role='zupnik',
            is_active=True,
            is_staff=True,
        )
        version = RegisterTemplateVersion(
            id=uuid.uuid4(),
            template=RegisterTemplate(
                id=uuid.uuid4(),
                code='test-template',
                event_type='baptism',
                name='Test',
            ),
            version_number=2,
            status=RegisterTemplateVersion.Status.DRAFT,
            field_schema=[],
            validation_schema={},
            print_configuration={},
        )
        selected = RegisterTemplateVersion.objects.select_for_update()
        with patch.object(
            type(selected),
            'get',
            return_value=version,
        ), patch.object(RegisterTemplateVersion, 'save') as save, patch(
            'core.models.WorkflowAuditEvent.objects.create'
        ), patch(
            'core.workflows.tenant_role_for_actor',
            return_value='zupnik',
        ):
            changed = perform_transition.__wrapped__(
                version,
                'publish',
                actor=transition_actor,
            )

        self.assertEqual(changed.status, RegisterTemplateVersion.Status.PUBLISHED)
        self.assertEqual(changed.published_by, transition_actor)
        self.assertIsNotNone(changed.published_at)
        self.assertIsNotNone(changed.effective_from)
        self.assertIn('published_at', save.call_args.kwargs['update_fields'])
