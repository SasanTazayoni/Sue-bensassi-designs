import logging

from django.conf import settings
from django.core.mail import send_mail
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST
from .models import NewsletterSubscription

logger = logging.getLogger(__name__)


@require_POST
def newsletter_subscribe(request):
    """
    A view to handle new sign ups to the newsletter mailing list.
    """

    email = request.POST.get("email")
    # is email provided?
    if not email:
        return JsonResponse({
            "success": False,
            "message": "A valid Email is required."
        })

    if not NewsletterSubscription.objects.filter(email=email).exists():
        # email not already subscribed > proceed
        NewsletterSubscription.objects.create(email=email)

        # The subscription is saved; a failed welcome email shouldn't turn
        # that into an error for the subscriber.
        try:
            subject = render_to_string(
                'newsletter/new_subscription_subject.txt').strip()
            body = render_to_string(
                'newsletter/new_subscription_body.txt',
                {'contact_email': settings.DEFAULT_FROM_EMAIL}
            )
            send_mail(
                subject,
                body,
                settings.DEFAULT_FROM_EMAIL,
                [email]
            )
        except Exception:  # pylint: disable=broad-exception-caught  # mail failure is only logged
            logger.exception('Could not send newsletter welcome email')

        return JsonResponse({
            "success": True,
            "message": "Thank you for subscribing!",
        })

    else:
        # found existing email subscribed > stop
        return JsonResponse({
            "success": False,
            "message": "This email is already subscribed.",
        })
