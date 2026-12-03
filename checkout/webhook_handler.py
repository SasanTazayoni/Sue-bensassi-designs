import logging

import stripe
from django.conf import settings
from django.contrib.auth.models import User
from django.http import HttpResponse

from profiles.models import UserProfile
from .models import Order
from .services import CartError, alert_owner, get_or_create_order

logger = logging.getLogger(__name__)


def _order_details_from_intent(intent, charge):
    """ Order fields from the shipping/billing details Stripe holds. """
    shipping = intent.get('shipping') or {}
    address = shipping.get('address') or {}
    billing = (charge or {}).get('billing_details') or {}
    return {
        'full_name': shipping.get('name') or billing.get('name') or '',
        'email': billing.get('email') or '',
        'phone_number': shipping.get('phone') or billing.get('phone') or '',
        'postcode': address.get('postal_code') or '',
        'town_or_city': address.get('city') or '',
        'street_address1': address.get('line1') or '',
        'street_address2': address.get('line2') or None,
        'county': address.get('state') or None,
    }


class StripeWH_Handler:
    """ Handle Stripe webhooks. """

    def __init__(self, request):
        self.request = request

    def handle_event(self, event):
        """ Handle a generic/unknown/unexpected webhook event. """

        return HttpResponse(
            content=f'Unhandled webhook received: {event["type"]}',
            status=200)

    def handle_payment_intent_succeeded(self, event):
        """
        Make sure a paid order exists. Usually the browser's checkout POST
        has already created it; if not (closed tab, lost connection), create
        it here from the same PaymentIntent. Never creates it twice.
        """

        intent = event.data.object
        pid = intent.id

        if Order.objects.filter(stripe_pid=pid).exists():
            return HttpResponse(
                content=f'Webhook received: {event["type"]} | order exists',
                status=200)

        try:
            stripe.api_key = settings.STRIPE_SECRET_KEY
            charge = stripe.PaymentIntent.retrieve(
                pid, expand=['latest_charge']
            ).latest_charge
        except stripe.error.StripeError:
            logger.exception('Webhook could not retrieve charge for %s', pid)
            return HttpResponse(status=500)  # Stripe will retry

        metadata = intent.get('metadata') or {}
        user_id = metadata.get('user_id')
        user = (
            User.objects.filter(pk=user_id).first()
            if user_id and str(user_id).isdigit() else None
        )
        profile = UserProfile.for_user(user) if user else None

        try:
            order, created = get_or_create_order(
                intent,
                _order_details_from_intent(intent, charge),
                user_profile=profile,
                save_info=metadata.get('save_info') == 'true',
            )
        except CartError:
            # Retrying can't fix this, so alert a human and acknowledge.
            alert_owner(
                'Paid order could not be created',
                f'PaymentIntent {pid} succeeded (£{intent.amount / 100:.2f}) '
                'but has no usable cart in its metadata. Contact the '
                'customer via the Stripe dashboard and create the order '
                'manually or refund it.',
            )
            return HttpResponse(
                content=f'Webhook received: {event["type"]} | no cart',
                status=200)
        except Exception:  # pylint: disable=broad-exception-caught  # logged; Stripe retries on 500
            logger.exception('Webhook could not create order for %s', pid)
            return HttpResponse(status=500)

        outcome = 'created order' if created else 'order exists'
        return HttpResponse(
            content=f'Webhook received: {event["type"]} | {outcome} '
                    f'{order.order_number}',
            status=200)

    def handle_payment_intent_payment_failed(self, event):
        """ Handle the payment_intent.payment_failed webhook from Stripe. """

        return HttpResponse(
            content=f'Webhook received: {event["type"]}',
            status=200)
