import json

from django import forms
from django.apps import apps
from django.contrib import admin

from core.business_audit import record_business_event
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.html import format_html

from admin_interface.models import Theme
from core.admin_imports import enable_app_model_import_export
from core.admin_filters import DateRangeFieldListFilter

from pastoral.admin_mixins import (
    ParishTechnicalAdminMixin,
    tenant_admin_request_allowed,
)
from django_multitenant.schema import with_tenant_schema
from pastoral.models import OtpChallenge, Parish, ParishMembership, User
from core.models import OPEN_ENDED_VALID_TO
from pastoral.services.permissions import (
    NAV_PAGES,
    settings_with_sidebar_visibility,
    sidebar_item_choices,
    sidebar_visibility_from_settings,
)

try:
    admin.site.unregister(Theme)
except admin.sites.NotRegistered:
    pass


class ParishAdminForm(forms.ModelForm):
    sidebar_items = forms.MultipleChoiceField(
        label='Stavke prikazane u sidebaru',
        required=False,
        choices=sidebar_item_choices(),
        widget=forms.CheckboxSelectMultiple,
        help_text=(
            'Označite pojedine stavke koje ova župa želi vidjeti. '
            'Skrivanje ne briše podatke i ne mijenja korisničke ovlasti.'
        ),
    )

    class Meta:
        model = Parish
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            visibility = sidebar_visibility_from_settings(
                getattr(self.instance, 'settings', None),
            )
            self.initial['sidebar_items'] = [
                page
                for page in NAV_PAGES
                if visibility.get(page, True)
            ]

    def save(self, commit=True):
        parish = super().save(commit=False)
        parish.settings = settings_with_sidebar_visibility(
            parish.settings,
            self.cleaned_data.get('sidebar_items', ()),
        )
        if commit:
            parish.save()
            self.save_m2m()
        return parish


@admin.register(Parish)
class ParishAdmin(ParishTechnicalAdminMixin, admin.ModelAdmin):
    """Postavke župe — ne dnevni pastoralni unos."""

    form = ParishAdminForm
    list_display = (
        'display_name', 'slug', 'tenant_id', 'lifecycle_status',
        'canonical_tradition', 'ecclesiastical_jurisdiction',
        'updated_at',
    )
    list_filter = (
        'lifecycle_status', 'canonical_tradition',
        'ecclesiastical_jurisdiction', 'default_liturgical_tradition',
    )
    search_fields = ('slug',)
    autocomplete_fields = (
        'ecclesiastical_jurisdiction',
        'default_liturgical_tradition',
    )
    readonly_fields = (
        'tenant_id', 'updated_at', 'settings_preview',
    )
    fields = (
        'tenant_id', 'slug', 'canonical_tradition',
        'ecclesiastical_jurisdiction', 'default_liturgical_tradition',
        'lifecycle_status',
        'sidebar_items', 'updated_at', 'settings_preview',
    )
    actions = None

    @admin.display(description='Župa', ordering='slug')
    def display_name(self, obj):
        return obj.settings.get('name') or obj.slug

    @admin.display(description='Postavke — samo pregled')
    def settings_preview(self, obj):
        rendered = json.dumps(
            obj.settings or {},
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        return format_html(
            '<pre style="max-height:360px;overflow:auto;padding:14px;border:1px solid #ddd;'
            'border-radius:6px;background:#f8f8f8;white-space:pre-wrap">{}</pre>',
            rendered,
        )

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, parish, form, change):
        parish.full_clean()
        super().save_model(request, parish, form, change)


class AdminUserCreationForm(forms.ModelForm):
    password1 = forms.CharField(label='Lozinka', widget=forms.PasswordInput)
    password2 = forms.CharField(label='Potvrda lozinke', widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ('email', 'name', 'role')

    def clean_password2(self):
        password1 = self.cleaned_data.get('password1')
        password2 = self.cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            raise ValidationError('Lozinke se ne podudaraju.')
        if password2:
            validate_password(password2, self.instance)
        return password2

    @with_tenant_schema
    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
        return user


class AdminUserChangeForm(forms.ModelForm):
    password = ReadOnlyPasswordHashField(label='Lozinka')

    class Meta:
        model = User
        fields = (
            'name', 'role', 'address',
            'phone_number', 'date_of_birth', 'password',
        )

    def clean_password(self):
        return self.initial.get('password')


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        if not obj.is_platform_owner and obj.role in {'zupnik', 'upravitelj'}:
            obj.is_staff = True
        if not obj.is_platform_owner:
            obj.is_superuser = False
        super().save_model(request, obj, form, change)
        parish = request.tenant_context.parish
        membership, created = ParishMembership.objects.get_or_create(
            parish=parish,
            user=obj,
            date_to=OPEN_ENDED_VALID_TO,
            defaults={
                'role': obj.role,
                'status': ParishMembership.Status.ACTIVE,
            },
        )
        if not created and membership.role != obj.role:
            membership.role = obj.role
            membership.save(update_fields=['role', 'updated_at'])
        record_business_event(
            instance=obj,
            event_type='user.update' if change else 'user.create',
            actor=request.user,
            channel='admin',
            changed_fields=[
                'credentials' if field == 'password' else field
                for field in form.changed_data
            ],
            metadata={'command': 'django_admin.user.save'},
        )

    add_form = AdminUserCreationForm
    form = AdminUserChangeForm
    model = User
    ordering = ('email',)
    search_fields = ('email', 'name', 'phone_number')
    list_filter = ('role', ('last_login', DateRangeFieldListFilter))
    list_display = (
        'email', 'name', 'role', 'last_login',
    )
    list_per_page = 20
    readonly_fields = ('id', 'last_login')
    fieldsets = (
        ('Identitet', {'fields': ('id', 'password', 'name', 'role')}),
        ('Kontakt', {'fields': ('address', 'phone_number', 'date_of_birth')}),
        ('Aktivnost', {'fields': ('last_login',)}),
    )
    add_fieldsets = (
        ('Novi korisnik', {
            'classes': ('wide',),
            'fields': (
                'email', 'name', 'role', 'password1', 'password2',
            ),
        }),
    )

    def has_module_permission(self, request):
        return tenant_admin_request_allowed(request)

    def has_view_permission(self, request, obj=None):
        if not tenant_admin_request_allowed(request):
            return False
        if obj is None:
            return True
        return ParishMembership.objects.filter(
            parish=request.tenant_context.parish,
            user=obj,
            date_to=OPEN_ENDED_VALID_TO,
        ).exists()

    def has_add_permission(self, request):
        return tenant_admin_request_allowed(request)

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if not tenant_admin_request_allowed(request):
            return queryset.none()
        member_ids = ParishMembership.objects.filter(
            parish=request.tenant_context.parish,
            date_to=OPEN_ENDED_VALID_TO,
            status__in=(
                ParishMembership.Status.ACTIVE,
                ParishMembership.Status.SUSPENDED,
            ),
        ).values_list('user_id', flat=True)
        return queryset.filter(pk__in=member_ids)


enable_app_model_import_export(
    *apps.get_app_config('pastoral').get_models(),
    User,
    excluded=(User, ParishMembership, OtpChallenge),
)
