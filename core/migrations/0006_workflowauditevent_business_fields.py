from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0005_backgroundtaskfailure'),
    ]

    operations = [
        migrations.AddField(
            model_name='workflowauditevent',
            name='changed_fields',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='workflowauditevent',
            name='channel',
            field=models.CharField(
                choices=[
                    ('portal', 'Portal'),
                    ('api', 'API'),
                    ('admin', 'Tehnička administracija'),
                    ('import', 'Import ili export'),
                    ('task', 'Pozadinski posao'),
                    ('internal', 'Interni servis'),
                ],
                db_index=True,
                default='internal',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='workflowauditevent',
            name='outcome',
            field=models.CharField(
                choices=[
                    ('success', 'Uspjeh'),
                    ('failure', 'Neuspjeh'),
                    ('denied', 'Odbijeno'),
                ],
                db_index=True,
                default='success',
                max_length=20,
            ),
        ),
        migrations.AlterModelOptions(
            name='workflowauditevent',
            options={
                'ordering': ('-created_at',),
                'verbose_name': 'Poslovni audit događaj',
                'verbose_name_plural': 'Poslovni audit događaji',
            },
        ),
    ]
