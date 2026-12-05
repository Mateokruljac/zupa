from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('ured', '0002_publicsubmission_workflow_status')]
    operations = [
        migrations.AddField(model_name='parishcalendarevent', name='event_time', field=models.TimeField(blank=True, null=True)),
        migrations.AddField(model_name='parishcalendarevent', name='end_time', field=models.TimeField(blank=True, null=True)),
        migrations.AddField(
            model_name='parishcalendarevent',
            name='notes',
            field=models.TextField(blank=True, default=''),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='parishcalendarevent',
            name='owner',
            field=models.CharField(blank=True, default='', max_length=160),
            preserve_default=False,
        ),
    ]
