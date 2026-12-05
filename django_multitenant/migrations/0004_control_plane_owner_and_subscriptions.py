from django.db import migrations, models


def demote_legacy_global_superusers(apps, schema_editor):
    user_model = apps.get_model('django_multitenant', 'User')
    user_model.objects.filter(is_superuser=True).update(is_superuser=False)


class Migration(migrations.Migration):

    dependencies = [
        ('django_multitenant', '0003_remove_tenant_appearance'),
    ]

    operations = [
        migrations.AddField(
            model_name='tenant',
            name='subscription_notes',
            field=models.TextField(blank=True, verbose_name='Napomena uz pretplatu'),
        ),
        migrations.AddField(
            model_name='tenant',
            name='subscription_plan',
            field=models.CharField(
                blank=True,
                default='pilot',
                max_length=80,
                verbose_name='Paket pretplate',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='subscription_started_on',
            field=models.DateField(
                blank=True,
                null=True,
                verbose_name='Početak pretplate',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='subscription_status',
            field=models.CharField(
                choices=[
                    ('trial', 'Probno razdoblje'),
                    ('active', 'Aktivna'),
                    ('past_due', 'Dospjela'),
                    ('cancelled', 'Otkazana'),
                ],
                db_index=True,
                default='trial',
                max_length=16,
                verbose_name='Status pretplate',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='subscription_valid_until',
            field=models.DateField(
                blank=True,
                db_index=True,
                null=True,
                verbose_name='Pretplata vrijedi do',
            ),
        ),
        migrations.AddField(
            model_name='user',
            name='is_platform_owner',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'Jedini račun koji smije otvoriti public control-plane i '
                    'upravljati svim tenantima.'
                ),
                verbose_name='Vlasnik platforme',
            ),
        ),
        migrations.RunPython(
            demote_legacy_global_superusers,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(
                condition=models.Q(('is_platform_owner', True)),
                fields=('is_platform_owner',),
                name='only_one_platform_owner',
            ),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(('is_platform_owner', False))
                    | models.Q(
                        ('is_active', True),
                        ('is_staff', True),
                        ('is_superuser', True),
                    )
                ),
                name='platform_owner_has_global_access',
            ),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(('is_superuser', False))
                    | models.Q(('is_platform_owner', True))
                ),
                name='superuser_is_platform_owner',
            ),
        ),
    ]
