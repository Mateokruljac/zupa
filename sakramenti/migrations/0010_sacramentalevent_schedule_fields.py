from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('sakramenti', '0009_sacramentalevent_correction_link')]
    operations = [
        migrations.AddField(model_name='sacramentalevent', name='duration_minutes', field=models.PositiveSmallIntegerField(default=60, verbose_name='Trajanje u minutama')),
        migrations.AddField(model_name='sacramentalevent', name='event_time', field=models.TimeField(blank=True, null=True, verbose_name='Vrijeme')),
    ]
