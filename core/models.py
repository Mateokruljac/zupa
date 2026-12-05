"""Zajedničke SCD/FACT baze za sve poslovne modele župe.

Ovaj modul je jedino mjesto na kojem žive `unified_key`, `date_from`/`date_to`
i `save_new`. Domenske aplikacije nasljeđuju tipove; ne smiju ponovno
implementirati verziranje.

Fizički PK je `id` (record_id uzorka). Otvoreni SCD2 red ima
`date_to = OPEN_ENDED_VALID_TO` (9999-12-31). SCD2 ažuriranje otkriva
promjenu usporedbom polja, ne hashom.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from django_multitenant.schema import TenantAwareManager, TenantBoundModel, tenant_context
from django_multitenant.schema import with_tenant_schema

UNIFIED_KEY_SEPARATOR = '::'
OPEN_ENDED_VALID_TO = date(9999, 12, 31)

ACTIVE_FLAG_CHOICES = (
    (True, 'Aktivno'),
    (False, 'Neaktivno'),
)

SCD2_TECHNICAL_FIELD_NAMES = frozenset({
    'id',
    'pk',
    'unified_key',
    'created_at',
    'updated_at',
    'date_from',
    'date_to',
})


def current_version_unique(*field_names, name: str) -> models.UniqueConstraint:
    """Parcijalni UNIQUE: najviše jedan otvoreni SCD2 red za zadana polja.

    Povijesne verzije smiju dijeliti isti poslovni identifikator.
    Bez ovog ograničenja `save_new` bi mogao ostaviti dva trenutačna reda.
    """
    return models.UniqueConstraint(
        fields=field_names,
        condition=models.Q(date_to=OPEN_ENDED_VALID_TO),
        name=name,
    )


def build_unified_key(instance, origin_field_names: list[str] | tuple[str, ...] | None) -> str:
    if not origin_field_names:
        raise ValueError('unified_key origin field names are required.')
    parts = []
    for field_path in origin_field_names:
        parts.append(str(_value_at_field_path(instance, field_path)))
    return UNIFIED_KEY_SEPARATOR.join(parts)


def _value_at_field_path(instance, field_path: str):
    current = instance
    for attribute_name in field_path.split('__'):
        current = getattr(current, attribute_name, None)
        if current is None:
            return ''
    return current


def _concrete_tracked_field_names(model_class, extra_excluded_names=None) -> list[str]:
    excluded_names = set(SCD2_TECHNICAL_FIELD_NAMES)
    if extra_excluded_names:
        excluded_names.update(extra_excluded_names)
    tracked_names = []
    for field in model_class._meta.get_fields():
        if not getattr(field, 'concrete', False):
            continue
        if getattr(field, 'auto_created', False) and not getattr(field, 'primary_key', False):
            continue
        if field.name in excluded_names:
            continue
        tracked_names.append(field.name)
    return tracked_names


class SCD1(TenantBoundModel):
    """Dimenzija tipa 1: overwrite u mjestu (osoba, vijeće, šifrarnici)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    unified_key = models.CharField(
        'Jedinstveni ključ',
        max_length=512,
        blank=True,
        db_index=True,
    )
    is_active = models.BooleanField(
        'Aktivno',
        choices=ACTIVE_FLAG_CHOICES,
        default=True,
        db_index=True,
    )
    created_at = models.DateTimeField('Kreirano', auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField('Ažurirano', auto_now=True)

    class Meta:
        abstract = True

    @with_tenant_schema
    def save(self, *args, **kwargs):
        origin_fields = kwargs.pop('unified_key_origin_fields', None)
        self._refresh_unified_key(origin_fields)
        return super().save(*args, **kwargs)

    @with_tenant_schema
    def save_new(self, unified_key_origin_fields=None, *args, **kwargs):
        self._refresh_unified_key(unified_key_origin_fields)
        super().save(*args, **kwargs)

    def _refresh_unified_key(self, origin_fields=None):
        field_names = origin_fields
        if field_names:
            self.unified_key = build_unified_key(self, field_names)
        elif not self.unified_key:
            self.unified_key = str(self.id or uuid.uuid4())

    def __str__(self):
        return self.unified_key


class CurrentSCD2Manager(TenantAwareManager):
    """Manager koji vraća samo otvorene SCD2 redove.

    `objects` i dalje vidi cijelu povijest. UI i operativni store moraju
    čitati ovaj manager; inače bi se ista ulica/obitelj pojavila više puta.
    """

    def get_queryset(self):
        return super().get_queryset().filter(date_to=OPEN_ENDED_VALID_TO)


class SCD2(TenantBoundModel):
    """Dimenzija tipa 2: materijalna izmjena zatvara stari red i otvara novi.

    Ne koristi se za osobe (to je SCD1) niti za činjenice poput krštenja.
    Djeca koja FK-om drže `id` roditelja moraju se nakon verzije preusmjeriti
    na novi otvoreni red — vidi `upsert_current_household`.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    unified_key = models.CharField(
        'Jedinstveni ključ',
        max_length=512,
        blank=True,
        db_index=True,
    )
    created_at = models.DateTimeField('Kreirano', auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField('Ažurirano', auto_now=True)
    date_from = models.DateField('Vrijedi od', default=date.today)
    date_to = models.DateField(
        'Vrijedi do',
        default=OPEN_ENDED_VALID_TO,
        db_index=True,
    )
    unified_key_origin_fields: tuple[str, ...] = ()
    scd2_save_exclude_fields: tuple[str, ...] = ()
    objects = TenantAwareManager()
    current = CurrentSCD2Manager()

    class Meta:
        abstract = True
        constraints = (
            models.CheckConstraint(
                condition=models.Q(date_to__gte=models.F('date_from')),
                name='%(app_label)s_%(class)s_valid_period',
            ),
        )

    @property
    def is_current(self) -> bool:
        return self.date_to == OPEN_ENDED_VALID_TO

    @with_tenant_schema
    def save(self, *args, **kwargs):
        origin_fields = kwargs.pop('unified_key_origin_fields', None)
        field_names = origin_fields or self.unified_key_origin_fields
        if field_names and (self._state.adding or not self.unified_key):
            self.unified_key = build_unified_key(self, field_names)
        elif not self.unified_key:
            self.unified_key = str(self.id or uuid.uuid4())
        return super().save(*args, **kwargs)

    @with_tenant_schema
    def save_new(self, exclude=None, unified_key_origin_fields=None, *args, **kwargs):
        """Spremi SCD2 zapis po pravilu verzije, ne običnim overwriteom.

        Novi identitet: zabranjuje drugi otvoreni red s istim `unified_key`.
        Postojeći otvoreni red: ako su se poslovna polja promijenila, zatvara
        ga (`date_to = jučer`) i umeće novi PK s istim `unified_key`.
        """
        model_class = type(self)
        if not self._state.adding:
            excluded = tuple(exclude or ()) + self.scd2_save_exclude_fields
            self._close_and_version_if_changed(excluded)
            return super().save(*args, **kwargs)

        origin_fields = unified_key_origin_fields or self.unified_key_origin_fields
        if origin_fields:
            self.unified_key = build_unified_key(self, origin_fields)
        elif not self.unified_key:
            self.unified_key = str(self.id or uuid.uuid4())
        if model_class.objects.filter(
            unified_key=self.unified_key,
            date_to=OPEN_ENDED_VALID_TO,
        ).exists():
            raise IntegrityError(
                f'A current row already exists for unified_key={self.unified_key}.'
            )
        if not self.date_from:
            self.date_from = timezone.localdate()
        self.date_to = OPEN_ENDED_VALID_TO
        return super().save(*args, **kwargs)

    @transaction.atomic
    @with_tenant_schema
    def _close_and_version_if_changed(self, extra_excluded_names=None):
        """Zaključava trenutačni red pa ga zatvara ako je sadržaj stvarno drugačiji.

        Polja u `scd2_save_exclude_fields` (npr. telefon, bilješke) namjerno
        ne pokreću novu verziju — to su ispravci tipfelera, ne povijest adrese.
        """
        model_class = type(self)
        stored_row = model_class.objects.select_for_update().get(pk=self.pk)
        if stored_row.date_to != OPEN_ENDED_VALID_TO:
            return
        tracked_field_names = _concrete_tracked_field_names(
            model_class,
            extra_excluded_names,
        )
        has_business_change = any(
            getattr(stored_row, field_name) != getattr(self, field_name)
            for field_name in tracked_field_names
        )
        if not has_business_change:
            return
        stored_row.date_to = timezone.localdate() - timedelta(days=1)
        stored_row.save(update_fields=['date_to', 'updated_at'])
        self.pk = None
        self.id = uuid.uuid4()
        self.unified_key = stored_row.unified_key
        self.date_from = timezone.localdate()
        self.date_to = OPEN_ENDED_VALID_TO

    def __str__(self):
        return self.unified_key


@with_tenant_schema
def upsert_current_scd2(model_class, lookup: dict, defaults: dict):
    """Nađe otvoreni SCD2 red ili ga kreira; materijalnu izmjenu verzira.

    Args:
        lookup:
            Poslovni identitet (npr. parish + public_identifier), nikad fizički `id`.
        defaults:
            Polja koja se upisuju na otvoreni red.

    Returns:
        Tuple (instancija, created). Ako je verzija zatvorila stari red,
        vraćena instanca ima novi `id`.

    Side effects:
        Može zatvoriti prethodni otvoreni red. Ne preusmjerava djecu s FK-om
        na stari `id` — to rade pozivatelji (`upsert_current_household`).
    """
    with tenant_context():
        current_row = model_class.current.filter(**lookup).first()
        if current_row is None:
            instance = model_class(**lookup, **defaults)
            instance.save_new()
            return instance, True
        for field_name, field_value in defaults.items():
            setattr(current_row, field_name, field_value)
        current_row.save_new()
        return current_row, False


@with_tenant_schema
def close_current_scd2_rows(queryset) -> int:
    """Zatvara otvorene redove umjesto DELETE.

    Povijest ostaje čitljiva. SCD2A dodatno gasi `is_active`.
    Fizikalno brisanje bi prekinulo FK-ove i izgubilo trag adrese/članstva.
    """
    with tenant_context():
        yesterday = timezone.localdate() - timedelta(days=1)
        closed = 0
        for row in queryset.filter(date_to=OPEN_ENDED_VALID_TO).iterator():
            row.date_to = yesterday
            if hasattr(row, 'is_active'):
                row.is_active = False
                row.save(update_fields=['date_to', 'is_active', 'updated_at'])
            else:
                row.save(update_fields=['date_to', 'updated_at'])
            closed += 1
        return closed


class SCD2A(SCD2):
    """SCD2 dimenzija koju možemo deaktivirati bez brisanja povijesti (ulica, kućanstvo)."""

    is_active = models.BooleanField(
        'Aktivno',
        choices=ACTIVE_FLAG_CHOICES,
        default=True,
        db_index=True,
    )

    class Meta:
        abstract = True


class FCTA(TenantBoundModel):
    """Činjenica s UUID primarnim ključem (sakramenti, blagajna, zadaci)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField('Kreirano', auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField('Ažurirano', auto_now=True)

    class Meta:
        abstract = True


class FCTB(TenantBoundModel):
    """Činjenica s integer PK — samo kad je visok volumen opravdan (npr. liturgijski kalendar)."""

    id = models.BigAutoField(primary_key=True, editable=False)
    created_at = models.DateTimeField('Kreirano', auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField('Ažurirano', auto_now=True)

    class Meta:
        abstract = True


class WorkflowAuditEvent(FCTA):
    """Nepromjenjiv trag svake domenske promjene poslovnog statusa."""

    class Channel(models.TextChoices):
        PORTAL = 'portal', 'Portal'
        API = 'api', 'API'
        ADMIN = 'admin', 'Tehnička administracija'
        IMPORT = 'import', 'Import ili export'
        TASK = 'task', 'Pozadinski posao'
        INTERNAL = 'internal', 'Interni servis'

    class Outcome(models.TextChoices):
        SUCCESS = 'success', 'Uspjeh'
        FAILURE = 'failure', 'Neuspjeh'
        DENIED = 'denied', 'Odbijeno'

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='workflow_audit_events',
    )
    model_label = models.CharField(max_length=120, db_index=True)
    target_id = models.CharField(max_length=100, db_index=True)
    action = models.CharField(max_length=80, db_index=True)
    source_status = models.CharField(max_length=80)
    target_status = models.CharField(max_length=80)
    correlation_id = models.UUIDField(default=uuid.uuid4, db_index=True)
    channel = models.CharField(
        max_length=20,
        choices=Channel.choices,
        default=Channel.INTERNAL,
        db_index=True,
    )
    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
        default=Outcome.SUCCESS,
        db_index=True,
    )
    changed_fields = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = (
            models.Index(
                fields=('model_label', 'target_id', 'created_at'),
                name='workflow_target_time',
            ),
        )
        verbose_name = 'Poslovni audit događaj'
        verbose_name_plural = 'Poslovni audit događaji'

    def __str__(self):
        return f'{self.model_label}:{self.target_id} · {self.action}'

    @with_tenant_schema
    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError('Audit statusnog prijelaza je nepromjenjiv.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Audit statusnog prijelaza se ne smije brisati.')


class BackgroundTaskFailure(FCTA):
    """Konačni neuspjeh odabranog poslovno važnog Celery taska."""

    task_id = models.CharField(max_length=100, unique=True)
    task_name = models.CharField(max_length=200, db_index=True)
    tenant_schema = models.CharField(max_length=63, db_index=True)
    exception_type = models.CharField(max_length=200)
    error_message = models.TextField()
    safe_context = models.JSONField(default=dict, blank=True)
    attempt_count = models.PositiveIntegerField(default=1)
    is_resolved = models.BooleanField(default=False, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='resolved_background_task_failures',
    )
    resolution_note = models.TextField(blank=True)

    class Meta:
        ordering = ('is_resolved', '-created_at')
        indexes = (
            models.Index(
                fields=('task_name', 'created_at'),
                name='bg_failure_task_time',
            ),
            models.Index(
                fields=('is_resolved', 'created_at'),
                name='bg_failure_status_time',
            ),
        )
        verbose_name = 'Pogreška pozadinskog posla'
        verbose_name_plural = 'Pogreške pozadinskih poslova'

    def __str__(self):
        failed_at = (
            self.created_at.strftime('%d.%m.%Y. %H:%M')
            if self.created_at
            else 'nije spremljeno'
        )
        return f'{self.task_name} · {failed_at}'


class SchedulingResource(SCD1):
    """Serijalizacijska točka za osobu, lokaciju ili drugi dijeljeni resurs."""

    unified_key_origin_fields = ('resource_type', 'normalized_key')

    resource_type = models.CharField(max_length=40)
    normalized_key = models.CharField(max_length=240)
    label = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=('resource_type', 'normalized_key'),
                name='unique_scheduling_resource',
            ),
        )
        ordering = ('resource_type', 'label')

    def __str__(self):
        return f'{self.resource_type}: {self.label or self.normalized_key}'


class ScheduleReservation(FCTA):
    """Normalizirani vremenski interval jednog izvornog zapisa i resursa."""

    class ConflictLevel(models.TextChoices):
        INFORMATION = 'information', 'Informacija'
        WARNING = 'warning', 'Upozorenje uz potvrdu'
        HARD = 'hard', 'Zabrana'

    resource = models.ForeignKey(
        SchedulingResource,
        on_delete=models.CASCADE,
        related_name='reservations',
    )
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField(db_index=True)
    conflict_level = models.CharField(
        max_length=16,
        choices=ConflictLevel.choices,
        default=ConflictLevel.WARNING,
    )
    source_model = models.CharField(max_length=120, db_index=True)
    source_id = models.CharField(max_length=100, db_index=True)
    title = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    override_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='confirmed_schedule_overrides',
    )

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F('starts_at')),
                name='schedule_reservation_positive_interval',
            ),
            models.UniqueConstraint(
                fields=('resource', 'source_model', 'source_id'),
                name='unique_source_resource_reservation',
            ),
        )
        indexes = (
            models.Index(
                fields=('resource', 'starts_at', 'ends_at'),
                name='schedule_resource_interval',
            ),
            models.Index(
                fields=('source_model', 'source_id'),
                name='schedule_source_lookup',
            ),
        )
        ordering = ('starts_at', 'resource')

    def __str__(self):
        return f'{self.title or self.source_model} · {self.starts_at:%d.%m.%Y. %H:%M}'


class Settings(SCD1):
    """Sistemski parametri tenanta (`application_settings`)."""

    PLATFORM_COLOR = 'PlatformColor'
    DEFAULT_PLATFORM_COLOR = (
        '{"bgColor": "#f5f3f8", "accentColor": "#9a8fb8", '
        '"colorScheme": "light", "customTheme": false, '
        '"primaryColor": "#4a3d6b", "themePresetId": "advent", '
        '"bgPatternColor": "#ebe8f0"}'
    )
    THEME_SETTING_KEYS = (
        'primaryColor',
        'accentColor',
        'bgColor',
        'bgPatternColor',
        'themePresetId',
        'customTheme',
        'colorScheme',
    )

    unified_key_origin_fields = ('name',)

    objects = models.Manager()

    name = models.CharField(max_length=50, unique=True)
    value = models.TextField()
    description = models.TextField()

    class Meta:
        db_table = 'application_settings'
        verbose_name = 'Postavka'
        verbose_name_plural = 'Settings'
        ordering = ('name',)

    def __str__(self):
        return self.name

    @classmethod
    def default_platform_color(cls) -> dict:
        return json.loads(cls.DEFAULT_PLATFORM_COLOR)

    @classmethod
    def load_platform_color(cls) -> dict:
        from django_multitenant.schema import tenant_schema_only

        with tenant_schema_only():
            row = cls.objects.filter(name=cls.PLATFORM_COLOR, is_active=True).first()
        if row is None:
            return cls.default_platform_color()
        try:
            parsed = json.loads(row.value)
        except (TypeError, json.JSONDecodeError):
            return cls.default_platform_color()
        if not isinstance(parsed, dict):
            return cls.default_platform_color()
        return {
            key: parsed[key]
            for key in cls.THEME_SETTING_KEYS
            if key in parsed
        }

    @classmethod
    def save_platform_color(cls, appearance: dict) -> dict:
        from django_multitenant.schema import tenant_schema_only

        stored = cls.default_platform_color()
        stored.update(cls.load_platform_color())
        for key in cls.THEME_SETTING_KEYS:
            if key in appearance and appearance[key] is not None:
                stored[key] = appearance[key]
        encoded = json.dumps(stored, ensure_ascii=False, sort_keys=True)
        with tenant_schema_only():
            row, _created = cls.objects.get_or_create(
                name=cls.PLATFORM_COLOR,
                defaults={
                    'value': encoded,
                    'description': 'Boje i način prikaza sučelja ovog tenanta.',
                },
            )
            row.value = encoded
            row.description = row.description or (
                'Boje i način prikaza sučelja ovog tenanta.'
            )
            row.save_new()
        return stored

