import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_backfill_schedule_reservations'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='BackgroundTaskFailure',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True, verbose_name='Kreirano')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Ažurirano')),
                ('task_id', models.CharField(max_length=100, unique=True)),
                ('task_name', models.CharField(db_index=True, max_length=200)),
                ('tenant_schema', models.CharField(db_index=True, max_length=63)),
                ('exception_type', models.CharField(max_length=200)),
                ('error_message', models.TextField()),
                ('safe_context', models.JSONField(blank=True, default=dict)),
                ('attempt_count', models.PositiveIntegerField(default=1)),
                ('is_resolved', models.BooleanField(db_index=True, default=False)),
                ('resolved_at', models.DateTimeField(blank=True, null=True)),
                ('resolution_note', models.TextField(blank=True)),
                ('resolved_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='resolved_background_task_failures', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Pogreška pozadinskog posla',
                'verbose_name_plural': 'Pogreške pozadinskih poslova',
                'ordering': ('is_resolved', '-created_at'),
            },
        ),
        migrations.AddIndex(
            model_name='backgroundtaskfailure',
            index=models.Index(fields=['task_name', 'created_at'], name='bg_failure_task_time'),
        ),
        migrations.AddIndex(
            model_name='backgroundtaskfailure',
            index=models.Index(fields=['is_resolved', 'created_at'], name='bg_failure_status_time'),
        ),
    ]
