from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import get_public_schema_name, schema_context

from django_multitenant.models import User


class Command(BaseCommand):
    help = (
        'Postavlja postojeći korisnički račun kao jedinog vlasnika platforme '
        'i uklanja globalni superuser status svim ostalim korisnicima.'
    )

    def add_arguments(self, parser):
        parser.add_argument('email')

    def handle(self, *args, **options):
        normalized_email = User.objects.normalize_email(options['email'])
        public_schema = get_public_schema_name()
        with schema_context(public_schema), transaction.atomic():
            try:
                owner = User.objects.select_for_update().get(
                    email__iexact=normalized_email,
                )
            except User.DoesNotExist as error:
                raise CommandError(
                    'Korisnik ne postoji. Najprije pokrenite createsuperuser.'
                ) from error

            User.objects.select_for_update().exclude(pk=owner.pk).filter(
                is_superuser=True,
            ).update(is_superuser=False, is_platform_owner=False)
            User.objects.select_for_update().exclude(pk=owner.pk).filter(
                is_platform_owner=True,
            ).update(is_platform_owner=False)

            owner.is_active = True
            owner.is_staff = True
            owner.is_superuser = True
            owner.is_platform_owner = True
            owner.save(update_fields=(
                'is_active',
                'is_staff',
                'is_superuser',
                'is_platform_owner',
                'unified_key',
                'updated_at',
            ))

        self.stdout.write(self.style.SUCCESS(
            f'{owner.email} je sada jedini vlasnik platforme.',
        ))
