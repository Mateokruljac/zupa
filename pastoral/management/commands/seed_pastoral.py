from django.core.management.base import BaseCommand

from pastoral.models import User
from pastoral.services.data import ParishDataService
from pastoral.services.memberships import provision_active_membership
from django_multitenant.schema import with_tenant_schema


class Command(BaseCommand):
    help = 'Učitaj demo podatke župe i demo korisnike'

    @with_tenant_schema
    def handle(self, *args, **options):
        svc = ParishDataService()
        svc.reset_demo()
        self.stdout.write(self.style.SUCCESS('Demo podaci župe učitani.'))

        demo_users = [
            ('ured@zupa-bdm-sb.hr', 'Župni ured', 'zupnik'),
            ('vikar@zupa-bdm-sb.hr', 'Vikar', 'vikar'),
            ('upravitelj@zupa-bdm-sb.hr', 'Upravitelj', 'upravitelj'),
        ]
        for email, name, role in demo_users:
            user, created = User.objects.get_or_create(
                email=email,
                defaults={'name': name, 'role': role},
            )
            if not created:
                user.role = role
                user.name = name
                user.save()
            user.set_password('pastoral-demo')
            user.is_staff = role in ('zupnik', 'upravitelj')
            if not user.is_platform_owner:
                user.is_superuser = False
            user.save()
            provision_active_membership(
                parish=svc.parish,
                user=user,
                role=role,
            )
            self.stdout.write(f'  {email} ({role})')

        self.stdout.write(self.style.SUCCESS('Gotovo.'))
