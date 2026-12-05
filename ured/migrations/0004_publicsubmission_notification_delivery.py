from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ured', '0003_parishcalendarevent_schedule_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='publicsubmission',
            name='notification_attempts',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='publicsubmission',
            name='notification_sent_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='publicsubmission',
            name='notification_started_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='publicsubmission',
            name='notification_task_id',
            field=models.CharField(blank=True, db_index=True, max_length=100),
        ),
    ]
