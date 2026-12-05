import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sakramenti', '0008_backfill_marriage_hash_history'),
    ]

    operations = [
        migrations.AddField(
            model_name='sacramentalevent',
            name='correction_reason',
            field=models.TextField(blank=True, verbose_name='Razlog ispravka'),
        ),
        migrations.AddField(
            model_name='sacramentalevent',
            name='previous_event',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='correction_events', to='sakramenti.sacramentalevent', verbose_name='Ispravljeni prethodni zapis'),
        ),
    ]
