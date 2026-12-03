"""
Checkout flow:

1. GET /checkout/ creates (or reuses) a Stripe PaymentIntent for the cart.
2. On submit, the browser POSTs to cache_checkout_data, which checks stock
   and sets the intent's amount and cart (metadata) from the session.
3. The browser confirms the card payment with Stripe.
4. The browser POSTs the delivery form to /checkout/. The server asks Stripe
   whether the intent really succeeded, then creates the order from it.

The Stripe webhook (webhook_handler.py) creates the same order from the
same intent if the browser never gets to step 4.
"""
import json
import logging

import stripe
from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import (
    render,
    redirect,
    reverse,
    get_object_or_404,
    HttpResponse
)
from django.views.decorators.http import require_POST

from cart.contexts import cart_contents
from profiles.models import UserProfile
from .forms import OrderForm
from .models import Order
from .services import (
    CartError,
    check_cart_can_be_bought,
    get_or_create_order,
    order_details_from_form,
    parse_cart,
    payment_intent_id,
    to_stripe_amount,
)

logger = logging.getLogger(__name__)

PAYMENT_ERROR_MESSAGE = (
    'Sorry, your payment cannot be processed right now. '
    'Please try again later.'
)
# Order numbers this session may view on the success page.
RECENT_ORDERS_KEY = 'recent_orders'


def _user_profile(request):
    if not request.user.is_authenticated:
        return None
    return UserProfile.objects.filter(user=request.user).first()


@require_POST
def cache_checkout_data(request):
    """
    Called by the browser just before it charges the card. Checks the cart
    can be bought, then sets the PaymentIntent's amount and cart from the
    session so the charge always matches the order.
    """
    pid = payment_intent_id(request.POST.get('client_secret', ''))
    # Only the intent created for this session's checkout can be changed.
    if not pid or pid != request.session.get('checkout_pid'):
        return HttpResponse(status=400)

    try:
        cart = parse_cart(request.session.get('cart', {}))
        total = check_cart_can_be_bought(cart)
    except CartError as error:
        messages.error(request, str(error))
        return HttpResponse(status=409)

    save_info = request.POST.get('save_info') == 'true'
    try:
        stripe.api_key = settings.STRIPE_SECRET_KEY
        stripe.PaymentIntent.modify(pid, amount=to_stripe_amount(total), metadata={
            'cart': json.dumps(cart),
            'save_info': 'true' if save_info else 'false',
            'user_id': str(request.user.pk) if request.user.is_authenticated else '',
        })
    except stripe.error.StripeError:
        logger.exception('Could not update PaymentIntent %s', pid)
        messages.error(request, PAYMENT_ERROR_MESSAGE)
        return HttpResponse(status=400)

    return HttpResponse(status=200)


def _payment_intent_for_session(request, amount):
    """
    Reuse this session's unpaid PaymentIntent (updating its amount) instead
    of creating a new one on every page load.
    """
    stripe.api_key = settings.STRIPE_SECRET_KEY
    pid = request.session.get('checkout_pid')
    if pid:
        intent = stripe.PaymentIntent.retrieve(pid)
        if intent.status == 'requires_payment_method':
            if intent.amount != amount:
                intent = stripe.PaymentIntent.modify(pid, amount=amount)
            return intent

    intent = stripe.PaymentIntent.create(
        amount=amount,
        currency=settings.STRIPE_CURRENCY,
    )
    request.session['checkout_pid'] = intent.id
    return intent


def checkout(request):
    if request.method == 'POST':
        return _place_order(request)

    if not request.session.get('cart'):
        messages.error(
            request,
            "There is nothing in your shopping cart at the moment."
        )
        return redirect(reverse('products'))

    total = cart_contents(request)['grand_total']
    if total <= 0:
        messages.error(
            request,
            'None of the items in your cart are available any more. '
            'Please review your cart.'
        )
        return redirect(reverse('view_cart'))

    try:
        intent = _payment_intent_for_session(request, to_stripe_amount(total))
    except stripe.error.StripeError:
        logger.exception('Could not create or update a PaymentIntent')
        messages.error(request, PAYMENT_ERROR_MESSAGE)
        return redirect(reverse('view_cart'))

    profile = _user_profile(request)
    if profile:
        order_form = OrderForm(initial={
            'full_name': profile.user.get_full_name(),
            'email': profile.user.email,
            'phone_number': profile.default_phone_number,
            'postcode': profile.default_postcode,
            'town_or_city': profile.default_town_or_city,
            'street_address1': profile.default_street_address1,
            'street_address2': profile.default_street_address2,
            'county': profile.default_county,
        })
    else:
        order_form = OrderForm()

    if not settings.STRIPE_PUBLIC_KEY:
        messages.warning(
            request,
            'Stripe public key is missing. Did you forget to set it '
            'in your environment?'
        )

    context = {
        'order_form': order_form,
        'stripe_public_key': settings.STRIPE_PUBLIC_KEY,
        'client_secret': intent.client_secret,
    }
    return render(request, 'checkout/checkout.html', context)


def _place_order(request):
    """
    Create the order after the browser reports a successful payment, but
    only once Stripe confirms the PaymentIntent really succeeded.
    """
    order_form = OrderForm(request.POST)
    if not order_form.is_valid():
        messages.error(
            request,
            'There was an error with your form. Please double check '
            'your information.'
        )
        return redirect(reverse('checkout'))

    pid = payment_intent_id(request.POST.get('client_secret', ''))
    if not pid or pid != request.session.get('checkout_pid'):
        messages.error(request, 'Missing payment information. Please try again.')
        return redirect(reverse('checkout'))

    try:
        stripe.api_key = settings.STRIPE_SECRET_KEY
        intent = stripe.PaymentIntent.retrieve(pid)
    except stripe.error.StripeError:
        logger.exception('Could not retrieve PaymentIntent %s', pid)
        messages.error(
            request,
            'We could not confirm your payment with our payment provider. '
            'If you were charged, you will receive a confirmation email '
            'shortly; otherwise please try again.'
        )
        return redirect(reverse('checkout'))

    if intent.status != 'succeeded':
        logger.warning(
            'Checkout POST for PaymentIntent %s with status %s',
            pid, intent.status,
        )
        messages.error(
            request,
            "Your payment hasn't been confirmed, so no order has been placed "
            "yet. If the payment completes you will receive a confirmation "
            "email."
        )
        return redirect(reverse('checkout'))

    try:
        order, _created = get_or_create_order(
            intent,
            order_details_from_form(order_form.cleaned_data),
            user_profile=_user_profile(request),
            save_info='save-info' in request.POST,
        )
    except CartError:
        logger.error('Paid PaymentIntent %s has no usable cart metadata', pid)
        messages.error(
            request,
            'Your payment went through but we could not record your order '
            f'automatically. Please contact us quoting reference {pid}.'
        )
        return redirect(reverse('view_cart'))

    request.session.pop('cart', None)
    request.session.pop('checkout_pid', None)
    recent = request.session.get(RECENT_ORDERS_KEY, [])
    request.session[RECENT_ORDERS_KEY] = (recent + [order.order_number])[-10:]
    return redirect(reverse('checkout_success', args=[order.order_number]))


def checkout_success(request, order_number):
    """
    Show a confirmation. Only the session that placed the order, or the
    logged-in owner of the order, may see it: it contains personal details.
    """
    order = get_object_or_404(Order, order_number=order_number)

    placed_in_this_session = (
        order_number in request.session.get(RECENT_ORDERS_KEY, [])
    )
    owned_by_user = (
        request.user.is_authenticated
        and order.user_profile is not None
        and order.user_profile.user_id == request.user.id
    )
    if not (placed_in_this_session or owned_by_user):
        raise Http404

    messages.success(
        request,
        f'Order successfully processed! Your order number is {order_number}. '
        f'A confirmation email will be sent to {order.email}.'
    )

    return render(request, 'checkout/checkout_success.html', {'order': order})
