import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django_tenants.models import DomainMixin, TenantMixin

from django_multitenant.schema import with_tenant_schema


class Tenant(TenantMixin):
    """Jedna župa = jedan PostgreSQL schema.

    Poslovni podaci žive u tenant schemi. Ovaj red i domena žive u `public`.
    """

    class SubscriptionStatus(models.TextChoices):
        TRIAL = 'trial', 'Probno razdoblje'
        ACTIVE = 'active', 'Aktivna'
        PAST_DUE = 'past_due', 'Dospjela'
        CANCELLED = 'cancelled', 'Otkazana'

    name = models.CharField('Naziv', max_length=255)
    created_on = models.DateTimeField('Kreirano', auto_now_add=True)
    subscription_plan = models.CharField(
        'Paket pretplate',
        max_length=80,
        blank=True,
        default='pilot',
    )
    subscription_status = models.CharField(
        'Status pretplate',
        max_length=16,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.TRIAL,
        db_index=True,
    )
    subscription_started_on = models.DateField(
        'Početak pretplate',
        null=True,
        blank=True,
    )
    subscription_valid_until = models.DateField(
        'Pretplata vrijedi do',
        null=True,
        blank=True,
        db_index=True,
    )
    subscription_notes = models.TextField('Napomena uz pretplatu', blank=True)
    auto_create_schema = True

    class Meta:
        db_table = 'tenant'
        verbose_name = 'Tenant'
        verbose_name_plural = 'Tenanti'

    def __str__(self):
        return self.name

    @property
    def subscription_is_expired(self) -> bool:
        return bool(
            self.subscription_valid_until
            and self.subscription_valid_until < timezone.localdate()
            and self.subscription_status != self.SubscriptionStatus.CANCELLED
        )

    @property
    def subscription_days_remaining(self) -> int | None:
        if self.subscription_valid_until is None:
            return None
        return (self.subscription_valid_until - timezone.localdate()).days

    def clean(self):
        super().clean()
        if (
            self.subscription_started_on
            and self.subscription_valid_until
            and self.subscription_valid_until < self.subscription_started_on
        ):
            raise ValidationError({
                'subscription_valid_until': (
                    'Datum isteka ne može biti prije početka pretplate.'
                ),
            })


class Domain(DomainMixin):
    class Meta:
        db_table = 'domain'
        verbose_name = 'Domena'
        verbose_name_plural = 'Domene'

    def __str__(self):
        return self.domain


class UserManager(BaseUserManager):
    """Korisnici žive u `public` (SHARED), vidljivi iz tenant schema search_patha."""

    @with_tenant_schema
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('User must have an email address.')
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    @with_tenant_schema
    def create_superuser(self, email, password=None, **extra_fields):
        if self.filter(is_platform_owner=True).exists():
            raise ValueError(
                'Platform owner već postoji. Koristite set_platform_owner za prijenos ovlasti.'
            )
        extra_fields.update({
            'is_staff': True,
            'is_superuser': True,
            'is_platform_owner': True,
        })
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Zajednički AUTH_USER_MODEL — tablica `users_user` u public schemi.

    `django.contrib.admin` u SHARED_APPS referencira ovu tablicu (`LogEntry`).
    """

    objects = UserManager()

    ROLE_CHOICES = [
        ('zupnik', 'Župnik'),
        ('vikar', 'Vikar'),
        ('upravitelj', 'Župni upravitelj'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, unique=True)
    email = models.EmailField(max_length=254, unique=True, db_index=True)
    name = models.CharField(max_length=100, db_index=True, blank=True, default='')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='zupnik')
    is_active = models.BooleanField(default=True, db_index=True)
    is_staff = models.BooleanField(default=False, db_index=True)
    is_platform_owner = models.BooleanField(
        'Vlasnik platforme',
        default=False,
        help_text=(
            'Jedini račun koji smije otvoriti public control-plane i upravljati '
            'svim tenantima.'
        ),
    )
    address = models.CharField(max_length=100, blank=True, default='')
    date_of_birth = models.DateField(null=True, blank=True)
    phone_number = models.CharField(max_length=20, blank=True, default='')
    unified_key = models.CharField(
        'Jedinstveni ključ',
        max_length=512,
        blank=True,
        db_index=True,
    )
    created_at = models.DateTimeField('Kreirano', auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField('Ažurirano', auto_now=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        db_table = 'users_user'
        verbose_name = 'Korisnik'
        verbose_name_plural = 'Korisnici'
        constraints = (
            models.UniqueConstraint(
                fields=('is_platform_owner',),
                condition=Q(is_platform_owner=True),
                name='only_one_platform_owner',
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_platform_owner=False)
                    | Q(is_staff=True, is_superuser=True, is_active=True)
                ),
                name='platform_owner_has_global_access',
            ),
            models.CheckConstraint(
                condition=Q(is_superuser=False) | Q(is_platform_owner=True),
                name='superuser_is_platform_owner',
            ),
        )

    @with_tenant_schema
    def save(self, *args, **kwargs):
        self.unified_key = self.email or self.unified_key
        if self.is_platform_owner:
            self.is_active = True
            self.is_staff = True
            self.is_superuser = True
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.email

    @property
    def role_label(self):
        return dict(self.ROLE_CHOICES).get(self.role, self.role)
