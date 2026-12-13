"""Explicitly provision or repair one membership in the selected tenant schema."""

from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django_tenants.utils import get_public_schema_name

from django_multitenant.models import User
from django_multitenant.schema import with_tenant_schema
from pastoral.models import Parish, ParishMembership
from pastoral.services.memberships import provision_active_membership


class Command(BaseCommand):
    help = 'Postavi aktivno članstvo postojećeg korisnika u trenutačnoj tenant schemi.'

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('role', choices=[value for value, _ in ParishMembership.Role.choices])

    @transaction.atomic
    @with_tenant_schema
    def handle(self, *args, **options):
        if connection.schema_name == get_public_schema_name():
            raise CommandError('Naredbu pokrenite kroz tenant_command --schema=<schema>.')

        parishes = list(Parish.objects.order_by('pk')[:2])
        if len(parishes) != 1:
            raise CommandError('Tenant schema mora sadržavati točno jednu župu.')

        user = User.objects.filter(email__iexact=options['email']).first()
        if user is None:
            raise CommandError('Korisnik s tom e-mail adresom ne postoji.')
        if user.is_platform_owner:
            raise CommandError('Platform owner ne može biti tenant korisnik.')

        try:
            membership, created = provision_active_membership(
                parish=parishes[0],
                user=user,
                role=options['role'],
            )
        except ValidationError as error:
            raise CommandError(str(error)) from error
        if options['role'] in {'zupnik', 'upravitelj'} and not user.is_staff:
            user.is_staff = True
            user.save(update_fields=['is_staff'])

        action = 'Kreirano' if created else 'Ažurirano'
        self.stdout.write(self.style.SUCCESS(
            f'{action} članstvo {membership.user.email} · {membership.role} '
            f'u schemi {connection.schema_name}.',
        ))
