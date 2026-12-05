import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_workflowauditevent'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SchedulingResource',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('unified_key', models.CharField(blank=True, db_index=True, max_length=512, verbose_name='Jedinstveni ključ')),
                ('is_active', models.BooleanField(choices=[(True, 'Aktivno'), (False, 'Neaktivno')], db_index=True, default=True, verbose_name='Aktivno')),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True, verbose_name='Kreirano')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Ažurirano')),
                ('resource_type', models.CharField(max_length=40)),
                ('normalized_key', models.CharField(max_length=240)),
                ('label', models.CharField(blank=True, max_length=240)),
            ],
            options={'ordering': ('resource_type', 'label')},
        ),
        migrations.CreateModel(
            name='ScheduleReservation',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True, null=True, verbose_name='Kreirano')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Ažurirano')),
                ('starts_at', models.DateTimeField(db_index=True)),
                ('ends_at', models.DateTimeField(db_index=True)),
                ('conflict_level', models.CharField(choices=[('information', 'Informacija'), ('warning', 'Upozorenje uz potvrdu'), ('hard', 'Zabrana')], default='warning', max_length=16)),
                ('source_model', models.CharField(db_index=True, max_length=120)),
                ('source_id', models.CharField(db_index=True, max_length=100)),
                ('title', models.CharField(blank=True, max_length=255)),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('override_confirmed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='confirmed_schedule_overrides', to=settings.AUTH_USER_MODEL)),
                ('resource', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='reservations', to='core.schedulingresource')),
            ],
            options={'ordering': ('starts_at', 'resource')},
        ),
        migrations.AddConstraint(
            model_name='schedulingresource',
            constraint=models.UniqueConstraint(fields=('resource_type', 'normalized_key'), name='unique_scheduling_resource'),
        ),
        migrations.AddConstraint(
            model_name='schedulereservation',
            constraint=models.CheckConstraint(condition=models.Q(('ends_at__gt', models.F('starts_at'))), name='schedule_reservation_positive_interval'),
        ),
        migrations.AddConstraint(
            model_name='schedulereservation',
            constraint=models.UniqueConstraint(fields=('resource', 'source_model', 'source_id'), name='unique_source_resource_reservation'),
        ),
        migrations.AddIndex(
            model_name='schedulereservation',
            index=models.Index(fields=['resource', 'starts_at', 'ends_at'], name='schedule_resource_interval'),
        ),
        migrations.AddIndex(
            model_name='schedulereservation',
            index=models.Index(fields=['source_model', 'source_id'], name='schedule_source_lookup'),
        ),
    ]
