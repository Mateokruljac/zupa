from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('liturgija', '0003_bulletinissue_withdrawn_status')]
    operations = [
        migrations.AddField(model_name='massscheduleslot', name='duration_minutes', field=models.PositiveSmallIntegerField(default=60)),
    ]
