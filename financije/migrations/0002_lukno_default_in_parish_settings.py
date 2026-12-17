from django.db import migrations


def copy_lukno_default_into_parish_settings(apps, schema_editor):
    FinanceSettings = apps.get_model('financije', 'FinanceSettings')
    Parish = apps.get_model('pastoral', 'Parish')
    for finance_settings in FinanceSettings.objects.all().iterator():
        parish = Parish.objects.filter(pk=finance_settings.parish_id).first()
        if parish is None:
            continue
        stored_settings = dict(parish.settings or {})
        stored_settings['luknoDefaultAmount'] = float(
            finance_settings.lukno_default_amount,
        )
        parish.settings = stored_settings
        parish.save(update_fields=['settings'])


def restore_finance_settings_from_parish_settings(apps, schema_editor):
    FinanceSettings = apps.get_model('financije', 'FinanceSettings')
    Parish = apps.get_model('pastoral', 'Parish')
    for parish in Parish.objects.all().iterator():
        stored_settings = parish.settings or {}
        if 'luknoDefaultAmount' not in stored_settings:
            continue
        FinanceSettings.objects.update_or_create(
            parish_id=parish.pk,
            defaults={
                'lukno_default_amount': stored_settings['luknoDefaultAmount'],
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ('financije', '0001_initial'),
        ('pastoral', '0003_remove_parish_diocese_delete_diocese'),
    ]

    operations = [
        migrations.RunPython(
            copy_lukno_default_into_parish_settings,
            restore_finance_settings_from_parish_settings,
        ),
        migrations.DeleteModel(
            name='FinanceSettings',
        ),
    ]
