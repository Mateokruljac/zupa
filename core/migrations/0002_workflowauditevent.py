import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='WorkflowAuditEvent',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True, verbose_name='Kreirano')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Ažurirano')),
                ('model_label', models.CharField(db_index=True, max_length=120)),
                ('target_id', models.CharField(db_index=True, max_length=100)),
                ('action', models.CharField(db_index=True, max_length=80)),
                ('source_status', models.CharField(max_length=80)),
                ('target_status', models.CharField(max_length=80)),
                ('correlation_id', models.UUIDField(db_index=True, default=uuid.uuid4)),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('actor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='workflow_audit_events', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Audit statusnog prijelaza',
                'verbose_name_plural': 'Audit statusnih prijelaza',
                'ordering': ('-created_at',),
            },
        ),
        migrations.AddIndex(
            model_name='workflowauditevent',
            index=models.Index(fields=['model_label', 'target_id', 'created_at'], name='workflow_target_time'),
        ),
    ]
