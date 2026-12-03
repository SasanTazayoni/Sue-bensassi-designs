import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from core.ratelimit import rate_limited
from .models import NewsletterSubscription

logger = logging.getLogger(__name__)

# Each sign-up emails the address given, so limit how many one visitor can
# make (stops the form being used to send mail to strangers in bulk, or to
# use up the shop's Gmail sending allowance).
SIGNUPS_PER_HOUR = 5


@require_POST
def newsletter_subscribe(request):
    """
    A view to handle new sign ups to the newsletter mailing list.
    """

    if rate_limited(request, 'newsletter', SIGNUPS_PER_HOUR, 60 * 60):
        logger.warning('Newsletter sign-up rate limit hit')
        return JsonResponse({
            "success": False,
            "message": "Too many sign-up attempts. Please try again later.",
        }, status=429)

    email = (request.POST.get("email") or '').strip()
    max_length = NewsletterSubscription._meta.get_field('email').max_length
    try:
        validate_email(email)
        # validate_email allows addresses longer than the database column,
        # which would be a 500 error on Postgres.
        if len(email) > max_length:
            raise ValidationError('Email address is too long.')
    except ValidationError:
        return JsonResponse({
            "success": False,
            "message": "A valid Email is required."
        })

    if NewsletterSubscription.objects.filter(email__iexact=email).exists():
        return JsonResponse({
            "success": False,
            "message": "This email is already subscribed.",
        })

    try:
        NewsletterSubscription.objects.create(email=email)
    except IntegrityError:
        # Someone subscribed the same address a moment ago.
        return JsonResponse({
            "success": False,
            "message": "This email is already subscribed.",
        })

    # The subscription is saved; a failed welcome email shouldn't turn
    # that into an error for the subscriber.
    try:
        subject = render_to_string(
            'newsletter/new_subscription_subject.txt').strip()
        body = render_to_string(
            'newsletter/new_subscription_body.txt',
            {'contact_email': settings.DEFAULT_FROM_EMAIL}
        )
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email])
    except Exception:  # pylint: disable=broad-exception-caught  # mail failure is only logged
        logger.exception('Could not send newsletter welcome email')

    return JsonResponse({
        "success": True,
        "message": "Thank you for subscribing!",
    })
