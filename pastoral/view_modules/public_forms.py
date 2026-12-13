import uuid

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django_ratelimit.decorators import ratelimit

from pastoral.services.data import ParishDataService
from sakramenti.forms_public import (
    PUBLIC_FORM_CLASSES,
    PUBLIC_FORM_INTROS,
)
from django_multitenant.schema import with_tenant_schema
from sakramenti.services.public_forms import (
    build_submission_payload,
    dispatch_public_submission_email,
)
from ured.services.public_submission_commands import (
    create_public_submission_from_payload,
)


PUBLIC_FORM_LABELS = {
    'prijava-krizma': 'Prijava za krizmu',
    'prijava-krsenje': 'Prijava za krštenje',
    'prijava-pricest': 'Prijava za prvu pričest',
    'prijava-ukop': 'Prijava za ukop',
    'prijava-vjencanje': 'Prijava za vjenčanje',
}
PUBLIC_FORMS = set(PUBLIC_FORM_LABELS)


def _store_public_submission(parish_data_service, submission_payload: dict):
    """Spremi prijavu uskom domenskom naredbom prije slanja obavijesti."""
    return create_public_submission_from_payload(
        parish=parish_data_service.parish,
        payload=submission_payload,
        source='public_portal',
    )


def public_index_view(request):
    parish_data_service = ParishDataService.for_request(request)
    parish_settings = parish_data_service.load_settings()
    return render(request, 'sakramenti/public/index.html', {
        'parish_settings': parish_settings,
    })


@require_http_methods(['GET', 'POST'])
@ratelimit(key='ip', rate='10/h', method='POST', block=False)
@with_tenant_schema
def public_form_view(request, form: str):
    if form not in PUBLIC_FORMS:
        raise Http404()

    parish_data_service = ParishDataService.for_request(request)
    parish_settings = parish_data_service.load_settings()
    parish_data = parish_data_service.load()
    streets = parish_data.get('streets', [])

    form_class = PUBLIC_FORM_CLASSES[form]
    form_kwargs = {
        'streets': streets,
        'parish_email': parish_settings.get('email', ''),
        'parish_phone': parish_settings.get('phone', ''),
    }

    response_status = 200
    if request.method == 'POST':
        public_form = form_class(request.POST, **form_kwargs)
        if getattr(request, 'limited', False):
            public_form.add_error(
                None,
                'Previše prijava s ove mreže. Pokušajte ponovno kasnije.',
            )
            response_status = 429
        elif public_form.is_valid():
            submission_payload = build_submission_payload(form, public_form)
            submission_payload['id'] = f'ps_{uuid.uuid4().hex}'
            stored_submission = _store_public_submission(
                parish_data_service,
                submission_payload,
            )

            email_was_queued, email_result = dispatch_public_submission_email(
                stored_submission,
            )
            if email_was_queued:
                messages.success(
                    request,
                    'Prijava je zaprimljena. Župni ured će vas kontaktirati na navedeni telefon.',
                )
            else:
                error_detail = (
                    email_result.get('detail')
                    or email_result.get('error', 'mail_failed')
                )
                messages.warning(
                    request,
                    'Prijava je spremljena, ali e-mail obavijest nije poslana '
                    f'({error_detail}). '
                    'Molimo nazovite župni ured.',
                )
            return redirect('pastoral:public_index')
    else:
        public_form = form_class(**form_kwargs)

    template_name = 'sakramenti/public/form.html'
    wizard_steps = []
    if getattr(public_form, 'STEPS', None):
        template_name = 'sakramenti/public/wizard.html'
        wizard_steps = [
            {
                'id': step_id,
                'label': step_label,
                'intro': public_form.STEP_INTROS.get(step_id, ''),
                'fields': public_form.fields_for_step(step_id),
            }
            for step_id, step_label in public_form.STEPS
        ]

    return render(request, template_name, {
        'form_slug': form,
        'form_title': PUBLIC_FORM_LABELS.get(form, form),
        'form_intro': PUBLIC_FORM_INTROS.get(form, ''),
        'form': public_form,
        'parish_settings': parish_settings,
        'street_not_listed': '__other__',
        'wizard_steps': wizard_steps,
    }, status=response_status)


def _legal_page_context(request, title):
    parish_settings = ParishDataService.for_request(request).load_settings()
    return {
        'parish_settings': parish_settings,
        'legal_title': title,
        'legal_updated': '28. 8. 2026.',
    }


def public_privacy_view(request):
    return render(
        request,
        'sakramenti/public/privacy.html',
        _legal_page_context(request, 'Politika privatnosti'),
    )


def public_terms_view(request):
    return render(
        request,
        'sakramenti/public/terms.html',
        _legal_page_context(request, 'Opći uvjeti korištenja'),
    )
