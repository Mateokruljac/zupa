from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('liturgija', '0002_calendar_readings'),
    ]

    operations = [
        migrations.AlterField(
            model_name='bulletinissue',
            name='status',
            field=models.CharField(choices=[('nacrt', 'Nacrt'), ('izdan', 'Izdan'), ('povucen', 'Povučen')], db_index=True, default='izdan', max_length=16, verbose_name='Status'),
        ),
    ]
