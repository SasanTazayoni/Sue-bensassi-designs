import logging

import stripe
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from checkout.webhook_handler import StripeWH_Handler

logger = logging.getLogger(__name__)


@require_POST
@csrf_exempt
def webhook(request):
    """ Listen for webhooks from Stripe. """

    sig_header = request.META.get('HTTP_STRIPE_SIGNATURE')
    if not sig_header:
        return HttpResponse(status=400)

    try:
        event = stripe.Webhook.construct_event(
            request.body, sig_header, settings.STRIPE_WH_SECRET
        )
    except (ValueError, stripe.error.SignatureVerificationError):
        # Invalid payload or signature. Don't echo error details back.
        logger.warning('Rejected a Stripe webhook with a bad payload/signature')
        return HttpResponse(status=400)

    handler = StripeWH_Handler(request)
    event_map = {
        'payment_intent.succeeded':
            handler.handle_payment_intent_succeeded,
        'payment_intent.payment_failed':
            handler.handle_payment_intent_payment_failed,
    }
    event_handler = event_map.get(event['type'], handler.handle_event)
    return event_handler(event)
