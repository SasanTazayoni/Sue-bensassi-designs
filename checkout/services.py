"""
Order creation shared by the checkout form POST and the Stripe webhook.

The Stripe PaymentIntent is the single source of truth: cache_checkout_data
sets both its amount and (in metadata) the cart that amount pays for, just
before the card is charged. Both paths build the order from that intent, so
what was charged and what was ordered always match.

Order.stripe_pid is unique, so whichever path runs first creates the order;
the other gets the same order back and nothing is done twice (stock is
decremented and emails are sent exactly once).
"""
import json
import logging
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import F
from django.template.loader import render_to_string

from products.models import Product
from .models import Order, OrderLineItem

logger = logging.getLogger(__name__)

ORDER_DETAIL_FIELDS = (
    'full_name', 'email', 'phone_number', 'postcode', 'town_or_city',
    'street_address1', 'street_address2', 'county',
)


class CartError(Exception):
    """ The cart can't be paid for or turned into an order. """


def payment_intent_id(client_secret):
    """
    Return the PaymentIntent id from a client secret
    ("pi_123_secret_abc" -> "pi_123"), or None if it isn't one.
    """
    if not client_secret or '_secret_' not in client_secret:
        return None
    pid = client_secret.split('_secret_')[0]
    return pid if pid.startswith('pi_') else None


def to_stripe_amount(total):
    """ Pounds (Decimal) -> pence (int), as Stripe expects. """
    return int((Decimal(total) * 100).quantize(Decimal('1')))


def parse_cart(raw_cart):
    """
    Validate a cart (dict, or its JSON from PaymentIntent metadata) and
    return {product_id_str: quantity_int}. Raises CartError.
    """
    if isinstance(raw_cart, str):
        try:
            raw_cart = json.loads(raw_cart)
        except ValueError:
            raise CartError('The cart could not be read.') from None
    if not isinstance(raw_cart, dict) or not raw_cart:
        raise CartError('Your cart is empty.')

    cart = {}
    for item_id, quantity in raw_cart.items():
        if not str(item_id).isdigit() or not isinstance(quantity, int) \
                or isinstance(quantity, bool) or quantity < 1:
            raise CartError('Your cart contains an invalid item.')
        cart[str(item_id)] = quantity
    return cart


def check_cart_can_be_bought(cart):
    """
    Before charging: every product must be on sale with enough stock.
    Returns the cart total. Raises CartError with a message for the shopper.
    """
    products = Product.active.in_bulk([int(pk) for pk in cart])
    total = Decimal('0')
    for item_id, quantity in cart.items():
        product = products.get(int(item_id))
        if product is None:
            raise CartError(
                'One of the products in your cart is no longer available. '
                'Please review your cart.'
            )
        if product.stock < quantity:
            raise CartError(
                f'Sorry, {product.name} only has {product.stock} left. '
                'Please adjust the quantity in your cart. You have not been '
                'charged.'
            )
        total += product.price * quantity
    return total


def order_details_from_form(cleaned_data):
    """ Order fields from a validated OrderForm. """
    return {field: cleaned_data.get(field) for field in ORDER_DETAIL_FIELDS}


def get_or_create_order(intent, order_details, user_profile=None,
                        save_info=False):
    """
    Return (order, created) for a succeeded PaymentIntent.

    Creates the order from the cart in the intent's metadata the first time
    it is called for that intent; later calls (the other checkout path,
    Stripe retries) get the existing order back. Raises CartError if the
    intent's metadata holds no usable cart.
    """
    existing = Order.objects.filter(stripe_pid=intent.id).first()
    if existing:
        return existing, False

    cart = parse_cart((intent.metadata or {}).get('cart'))

    try:
        with transaction.atomic():
            order, stock_problems = _create_order(
                intent.id, cart, order_details, user_profile
            )
    except IntegrityError:
        # The other checkout path created this order at the same moment.
        # This transaction (and its stock changes) was rolled back.
        return Order.objects.get(stripe_pid=intent.id), False

    paid = Decimal(intent.amount) / 100
    if order.grand_total != paid:
        logger.error(
            'Order %s total £%s differs from the £%s charged (PaymentIntent '
            '%s). Check prices and refund or charge the difference.',
            order.order_number, order.grand_total, paid, intent.id,
        )

    if save_info and user_profile is not None:
        _save_delivery_details(user_profile, order)

    send_order_emails(order, stock_problems)
    return order, True


def _create_order(pid, cart, order_details, user_profile):
    order = Order.objects.create(
        stripe_pid=pid,
        original_cart=json.dumps(cart),
        user_profile=user_profile,
        **order_details,
    )

    # The customer has already paid, so removed products are still sold
    # (Product.objects, not Product.active) and a stock shortfall doesn't
    # cancel the order: stock is set to 0 and the owner is alerted instead.
    products = Product.objects.in_bulk([int(pk) for pk in cart])
    line_items = []
    stock_problems = []
    for item_id, quantity in cart.items():
        product = products.get(int(item_id))
        if product is None:
            # Hard-deleted (only possible for never-ordered products).
            stock_problems.append(f'product #{item_id} no longer exists')
            continue
        updated = Product.objects.filter(
            pk=product.pk, stock__gte=quantity
        ).update(stock=F('stock') - quantity)
        if not updated:
            Product.objects.filter(pk=product.pk).update(stock=0)
            stock_problems.append(
                f'{product.name}: ordered {quantity}, not enough stock'
            )
        line_items.append(OrderLineItem(
            order=order,
            product=product,
            quantity=quantity,
            product_name=product.name,
            unit_price=product.price,
            lineitem_total=product.price * quantity,
        ))

    # One insert for all line items, then one total update (bulk_create
    # skips the per-item save() and post_save signal).
    OrderLineItem.objects.bulk_create(line_items)
    order.update_total()

    if stock_problems:
        logger.error(
            'Order %s was paid but has stock problems: %s',
            order.order_number, '; '.join(stock_problems),
        )
    return order, stock_problems


def _save_delivery_details(user_profile, order):
    user_profile.default_phone_number = order.phone_number
    user_profile.default_street_address1 = order.street_address1
    user_profile.default_street_address2 = order.street_address2
    user_profile.default_town_or_city = order.town_or_city
    user_profile.default_county = order.county
    user_profile.default_postcode = order.postcode
    user_profile.save()


def send_order_emails(order, stock_problems=()):
    """
    Send the customer confirmation and the owner notification. A failure is
    logged and never stops the order being saved or the response returning.
    """
    context = {
        'order': order,
        'contact_email': settings.DEFAULT_FROM_EMAIL,
        'stock_problems': stock_problems,
    }
    emails = [
        ('confirmation_email', order.email),
        ('purchase_notification', settings.TEMP_EMAIL),
    ]
    for template, recipient in emails:
        try:
            subject = render_to_string(
                f'checkout/confirmation_emails/{template}_subject.txt', context
            ).strip()
            body = render_to_string(
                f'checkout/confirmation_emails/{template}_body.txt', context
            )
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient])
        except Exception:  # pylint: disable=broad-exception-caught  # mail failure must not lose the order
            logger.exception(
                'Could not send %s email for order %s',
                template, order.order_number,
            )


def alert_owner(subject, message):
    """ Email the shop owner about a problem that needs a human. """
    logger.error('%s: %s', subject, message)
    try:
        send_mail(
            f'[Sue Bensassi Designs] {subject}', message,
            settings.DEFAULT_FROM_EMAIL, [settings.TEMP_EMAIL],
        )
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception('Could not send owner alert: %s', subject)
