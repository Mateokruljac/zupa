from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ured', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='publicsubmission',
            name='status',
            field=models.CharField(choices=[('nova', 'Nova'), ('u_obradi', 'U obradi'), ('preuzeto', 'Uvezena u evidenciju'), ('duplikat', 'Duplikat'), ('arhivirano', 'Arhivirana')], db_index=True, default='nova', max_length=40),
        ),
    ]
