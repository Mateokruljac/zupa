from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('liturgija', '0004_massscheduleslot_duration'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='liturgicalcalendarentry',
            constraint=models.UniqueConstraint(
                fields=('provider', 'date', 'name'),
                name='litcal_provider_date_name_uq',
            ),
        ),
    ]
