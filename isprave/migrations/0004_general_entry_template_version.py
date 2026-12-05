import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone


def bind_existing_general_entries(apps, schema_editor):
    GeneralRegisterEntry = apps.get_model('isprave', 'GeneralRegisterEntry')
    RegisterTemplateVersion = apps.get_model('isprave', 'RegisterTemplateVersion')

    for entry in GeneralRegisterEntry.objects.filter(
        template_version__isnull=True,
        register_book_year__register_book__template_version__isnull=False,
    ).select_related('register_book_year__register_book').iterator():
        entry.template_version_id = (
            entry.register_book_year.register_book.template_version_id
        )
        entry.save(update_fields=('template_version',))

    RegisterTemplateVersion.objects.filter(
        template__code__endswith='-register-compatibility',
        status='draft',
    ).update(
        status='published',
        published_at=timezone.now(),
    )
    RegisterTemplateVersion.objects.filter(
        template__code__endswith='-register-compatibility',
        status='published',
        published_at__isnull=True,
    ).update(
        published_at=timezone.now(),
    )


class Migration(migrations.Migration):
    dependencies = [('isprave', '0003_alter_registerbook_registry_type')]

    operations = [
        migrations.AddField(
            model_name='generalregisterentry',
            name='custom_values',
            field=models.JSONField(
                blank=True,
                default=dict,
                verbose_name='Dodatna polja predloška',
            ),
        ),
        migrations.AddField(
            model_name='generalregisterentry',
            name='template_version',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='general_entries',
                to='isprave.registertemplateversion',
                verbose_name='Verzija predloška',
            ),
        ),
        migrations.RunPython(bind_existing_general_entries, migrations.RunPython.noop),
    ]
