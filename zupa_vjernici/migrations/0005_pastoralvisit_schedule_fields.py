from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('zupa_vjernici', '0004_split_church_donations_into_categories')]
    operations = [
        migrations.AddField(model_name='pastoralvisit', name='duration_minutes', field=models.PositiveSmallIntegerField(default=60)),
        migrations.AddField(model_name='pastoralvisit', name='scheduled_time', field=models.TimeField(blank=True, null=True)),
    ]
