import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from core.ratelimit import rate_limited
from profiles.models import UserProfile
from .forms import ContactForm
from .models import Enquiry

logger = logging.getLogger(__name__)

# Each enquiry emails the shop, so limit how many one visitor can send.
ENQUIRIES_PER_HOUR = 5


def _lock_email(form, email):
    """
    Show the email but don't accept changes to it. A disabled field ignores
    whatever the browser posts and always uses `initial`, so the lock can't
    be bypassed by editing the page.
    """
    form.initial['email'] = email
    form.fields['email'].initial = email
    form.fields['email'].disabled = True
    form.fields['email'].widget.attrs['readonly'] = True
    form.fields['email'].widget.attrs['class'] = 'form-control text-muted'


def contact(request):
    """ Renders the contact page and handles form submission. """

    locked_email = request.user.email if request.user.is_authenticated else None

    if request.method == 'POST':
        if rate_limited(request, 'contact', ENQUIRIES_PER_HOUR, 60 * 60):
            logger.warning('Contact form rate limit hit')
            messages.error(
                request,
                'You have sent several enquiries recently. Please try again '
                'later, or call us on the number shown on this page.'
            )
            return redirect('contact')

        form = ContactForm(request.POST)
        if locked_email:
            _lock_email(form, locked_email)

        if form.is_valid():
            name = form.cleaned_data['name']
            email = form.cleaned_data['email']
            message = form.cleaned_data['message']

            user_profile = (
                UserProfile.objects.filter(user=request.user).first()
                if request.user.is_authenticated else None
            )
            Enquiry.objects.create(
                name=name,
                email=email,
                message=message,
                user_profile=user_profile,
            )

            # The enquiry is saved (and visible in the admin) whether or not
            # the notification email goes out, so a mail failure is logged
            # rather than telling the visitor to send it again.
            try:
                send_mail(
                    f"New Enquiry from {name}",
                    f"Name: {name}\nEmail: {email}\n\nMessage:\n{message}",
                    settings.DEFAULT_FROM_EMAIL,
                    [settings.DEFAULT_FROM_EMAIL],
                )
            except Exception:  # pylint: disable=broad-exception-caught  # logged; enquiry already saved
                logger.exception('Could not send enquiry notification email')

            messages.success(
                request,
                'Your enquiry has been sent successfully.'
            )
            return redirect('contact_success')

        messages.error(
            request,
            'The form data you entered was invalid. '
            'Please check the form and try again.'
        )
    else:
        form = ContactForm()
        if locked_email:
            _lock_email(form, locked_email)

    return render(request, 'contact/contact.html', {'form': form})


def contact_success(request):
    """ Renders the contact success page. """

    return render(request, 'contact/contact_success.html')


@login_required
def edit_enquiry(request, enquiry_id):
    """ Edit an existing enquiry. The email address can't be changed. """

    enquiry = get_object_or_404(Enquiry, pk=enquiry_id)
    if not enquiry.user_profile or enquiry.user_profile.user != request.user:
        raise Http404

    initial = {
        'name': enquiry.name,
        'email': enquiry.email,
        'message': enquiry.message,
    }

    if request.method == 'POST':
        form = ContactForm(request.POST, initial=initial)
        _lock_email(form, enquiry.email)
        if form.is_valid():
            enquiry.name = form.cleaned_data['name']
            enquiry.message = form.cleaned_data['message']
            enquiry.save(update_fields=['name', 'message'])
            messages.success(request, 'Enquiry updated.')
            return redirect('profile')
        messages.error(
            request,
            'The form data you entered was invalid. '
            'Please check the form and try again.'
        )
    else:
        form = ContactForm(initial=initial)
        _lock_email(form, enquiry.email)

    return render(
        request,
        'contact/edit_enquiry.html', {'form': form, 'enquiry_id': enquiry_id}
    )


@require_POST
@login_required
def delete_enquiry(request, enquiry_id):
    """
    Delete an existing enquiry. POST only: the confirmation step is the
    modal on the profile page (there is no separate confirmation page).
    """

    enquiry = get_object_or_404(
        Enquiry, id=enquiry_id, user_profile__user=request.user
    )
    enquiry.delete()
    messages.success(request, 'Enquiry deleted successfully.')
    return redirect('profile')
