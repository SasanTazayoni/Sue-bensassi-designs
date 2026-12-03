"""
Tests for the payment pipeline: checkout page, cache_checkout_data, placing
the order, the confirmation page and the Stripe webhook.

Stripe is always mocked; these tests never contact the Stripe API.
"""
import json
import smtplib
from decimal import Decimal
from unittest.mock import patch

import stripe
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core import mail
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from checkout.models import Order
from checkout.services import get_or_create_order
from products.models import Product
from profiles.models import UserProfile

PID = 'pi_test123'
CLIENT_SECRET = f'{PID}_secret_abc'
KEY = 'sk_test_fake'

SHIPPING = {
    'name': 'Test Shopper',
    'phone': '07000000000',
    'address': {
        'line1': '1 Test Street', 'line2': None, 'city': 'Testville',
        'state': None, 'postal_code': 'TE1 1ST', 'country': 'GB',
    },
}

FORM_DATA = {
    'full_name': 'Test Shopper',
    'email': 'buyer@example.com',
    'phone_number': '07000000000',
    'street_address1': '1 Test Street',
    'street_address2': '',
    'town_or_city': 'Testville',
    'postcode': 'TE1 1ST',
    'county': '',
    'client_secret': CLIENT_SECRET,
}


def make_intent(**kwargs):
    return stripe.PaymentIntent.construct_from(intent_data(**kwargs), KEY)


def intent_data(pid=PID, amount=2000, status='succeeded', cart=None,
                save_info='false', user_id='', with_charge=False):
    metadata = {'save_info': save_info, 'user_id': user_id}
    if cart is not None:
        metadata['cart'] = json.dumps(cart)
    data = {
        'id': pid, 'object': 'payment_intent', 'amount': amount,
        'currency': 'gbp', 'status': status,
        'client_secret': f'{pid}_secret_abc', 'metadata': metadata,
        'shipping': SHIPPING,
    }
    if with_charge:
        data['latest_charge'] = {
            'id': 'ch_1', 'object': 'charge',
            'billing_details': {
                'email': 'buyer@example.com', 'name': 'Test Shopper',
                'phone': None,
            },
        }
    return data


stripe_settings = override_settings(
    STRIPE_SECRET_KEY=KEY,
    STRIPE_PUBLIC_KEY='pk_test_fake',
    STRIPE_WH_SECRET='whsec_fake',
    STRIPE_CURRENCY='gbp',
    TEMP_EMAIL='owner@example.com',
    DEFAULT_FROM_EMAIL='shop@example.com',
)


class PaymentTestCase(TestCase):

    def setUp(self):
        self.product = Product.objects.create(
            name='Floral Board', description='x', price=Decimal('10.00'),
            stock=5,
        )
        self.cart = {str(self.product.id): 2}

    def set_session(self, **values):
        session = self.client.session
        for key, value in values.items():
            session[key] = value
        session.save()


@stripe_settings
class CheckoutPageTests(PaymentTestCase):
    """ GET /checkout/ (PERF2, COR6). """

    @patch('stripe.PaymentIntent.create')
    def test_creates_intent_for_cart_total(self, create):
        create.return_value = make_intent(status='requires_payment_method')
        self.set_session(cart=self.cart)

        response = self.client.get(reverse('checkout'))

        self.assertEqual(response.status_code, 200)
        create.assert_called_once_with(amount=2000, currency='gbp')
        self.assertEqual(self.client.session['checkout_pid'], PID)
        self.assertContains(response, CLIENT_SECRET)

    @patch('stripe.PaymentIntent.modify')
    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.PaymentIntent.create')
    def test_refresh_reuses_the_same_intent(self, create, retrieve, modify):
        retrieve.return_value = make_intent(status='requires_payment_method')
        self.set_session(cart=self.cart, checkout_pid=PID)

        self.client.get(reverse('checkout'))

        create.assert_not_called()
        modify.assert_not_called()

    @patch('stripe.PaymentIntent.modify')
    @patch('stripe.PaymentIntent.retrieve')
    def test_changed_cart_updates_intent_amount(self, retrieve, modify):
        retrieve.return_value = make_intent(status='requires_payment_method')
        modify.return_value = make_intent(
            amount=3000, status='requires_payment_method')
        self.set_session(cart={str(self.product.id): 3}, checkout_pid=PID)

        self.client.get(reverse('checkout'))

        modify.assert_called_once_with(PID, amount=3000)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.PaymentIntent.create')
    def test_new_intent_after_previous_one_was_paid(self, create, retrieve):
        retrieve.return_value = make_intent(status='succeeded')
        create.return_value = make_intent(
            pid='pi_new', status='requires_payment_method')
        self.set_session(cart=self.cart, checkout_pid=PID)

        self.client.get(reverse('checkout'))

        create.assert_called_once()
        self.assertEqual(self.client.session['checkout_pid'], 'pi_new')

    @patch('stripe.PaymentIntent.create',
           side_effect=stripe.error.APIConnectionError('Stripe is down'))
    def test_stripe_error_redirects_to_cart(self, _create):
        self.set_session(cart=self.cart)

        response = self.client.get(reverse('checkout'))

        self.assertRedirects(response, reverse('view_cart'),
                             fetch_redirect_response=False)

    @patch('stripe.PaymentIntent.create')
    def test_cart_of_only_removed_products(self, create):
        self.product.is_active = False
        self.product.save()
        self.set_session(cart=self.cart)

        response = self.client.get(reverse('checkout'))

        self.assertRedirects(response, reverse('view_cart'),
                             fetch_redirect_response=False)
        create.assert_not_called()


@stripe_settings
class CacheCheckoutDataTests(PaymentTestCase):
    """ The pre-payment step: stock check, amount and cart metadata. """

    def setUp(self):
        super().setUp()
        self.set_session(cart=self.cart, checkout_pid=PID)

    def post(self, **extra):
        data = {'client_secret': CLIENT_SECRET, 'save_info': 'true'}
        data.update(extra)
        return self.client.post(reverse('cache_checkout_data'), data)

    @patch('stripe.PaymentIntent.modify')
    def test_sets_amount_and_cart_from_session(self, modify):
        response = self.post()

        self.assertEqual(response.status_code, 200)
        modify.assert_called_once_with(PID, amount=2000, metadata={
            'cart': json.dumps(self.cart),
            'save_info': 'true',
            'user_id': '',
        })

    @patch('stripe.PaymentIntent.modify')
    def test_save_info_false_is_recorded_as_false(self, modify):
        self.post(save_info='false')
        self.assertEqual(modify.call_args.kwargs['metadata']['save_info'],
                         'false')

    @patch('stripe.PaymentIntent.modify')
    def test_logged_in_user_id_recorded(self, modify):
        user = User.objects.create_user('shopper', 's@example.com', 'pw')
        self.client.force_login(user)
        self.set_session(cart=self.cart, checkout_pid=PID)

        self.post()

        self.assertEqual(modify.call_args.kwargs['metadata']['user_id'],
                         str(user.pk))

    @patch('stripe.PaymentIntent.modify')
    def test_intent_from_another_session_rejected(self, modify):
        response = self.post(client_secret='pi_other_secret_abc')
        self.assertEqual(response.status_code, 400)
        modify.assert_not_called()

    @patch('stripe.PaymentIntent.modify')
    def test_not_enough_stock_stops_payment(self, modify):
        self.set_session(cart={str(self.product.id): 9})
        response = self.post()

        self.assertEqual(response.status_code, 409)
        modify.assert_not_called()
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('not been charged' in m for m in messages))

    @patch('stripe.PaymentIntent.modify')
    def test_removed_product_stops_payment(self, modify):
        self.product.is_active = False
        self.product.save()
        self.assertEqual(self.post().status_code, 409)
        modify.assert_not_called()

    @patch('stripe.PaymentIntent.modify',
           side_effect=stripe.error.APIError('internal detail xyz'))
    def test_stripe_error_does_not_leak_details(self, _modify):
        response = self.post()
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(b'internal detail xyz', response.content)

    def test_get_not_allowed(self):
        self.assertEqual(
            self.client.get(reverse('cache_checkout_data')).status_code, 405)


@stripe_settings
class PlaceOrderTests(PaymentTestCase):
    """ POST /checkout/ after the browser reports payment (SEC1, T2). """

    def setUp(self):
        super().setUp()
        self.set_session(cart=self.cart, checkout_pid=PID)

    def place_order(self, **extra):
        data = dict(FORM_DATA)
        data.update(extra)
        return self.client.post(reverse('checkout'), data)

    @patch('stripe.PaymentIntent.retrieve',
           side_effect=stripe.error.InvalidRequestError('No such intent', 'id'))
    def test_made_up_client_secret_creates_no_order(self, _retrieve):
        response = self.place_order()

        self.assertRedirects(response, reverse('checkout'),
                             fetch_redirect_response=False)
        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    @patch('stripe.PaymentIntent.retrieve')
    def test_unpaid_intent_creates_no_order(self, retrieve):
        retrieve.return_value = make_intent(
            status='requires_payment_method', cart=self.cart)
        self.place_order()
        self.assertFalse(Order.objects.exists())

    @patch('stripe.PaymentIntent.retrieve')
    def test_intent_from_another_session_rejected(self, retrieve):
        self.place_order(client_secret='pi_other_secret_abc')
        retrieve.assert_not_called()
        self.assertFalse(Order.objects.exists())

    @patch('stripe.PaymentIntent.retrieve')
    def test_paid_intent_creates_order(self, retrieve):
        retrieve.return_value = make_intent(cart=self.cart)

        response = self.place_order()

        order = Order.objects.get()
        self.assertRedirects(
            response, reverse('checkout_success', args=[order.order_number]),
            fetch_redirect_response=False)
        self.assertEqual(order.stripe_pid, PID)
        self.assertEqual(order.grand_total, Decimal('20.00'))
        self.assertEqual(order.lineitems.get().quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertNotIn('cart', self.client.session)
        self.assertNotIn('checkout_pid', self.client.session)
        self.assertEqual(
            sorted(m.to[0] for m in mail.outbox),
            ['buyer@example.com', 'owner@example.com'])

    @patch('stripe.PaymentIntent.retrieve')
    def test_order_matches_what_was_paid_not_later_session_cart(self, retrieve):
        retrieve.return_value = make_intent(cart=self.cart)
        self.set_session(cart={str(self.product.id): 5})  # changed in another tab

        self.place_order()

        self.assertEqual(Order.objects.get().lineitems.get().quantity, 2)

    @patch('stripe.PaymentIntent.retrieve')
    def test_resubmitting_does_not_duplicate(self, retrieve):
        retrieve.return_value = make_intent(cart=self.cart)
        self.place_order()
        self.set_session(checkout_pid=PID)  # e.g. browser back + resubmit
        self.place_order()

        self.assertEqual(Order.objects.count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(len(mail.outbox), 2)

    @patch('stripe.PaymentIntent.retrieve')
    def test_logged_in_save_info_updates_profile(self, retrieve):
        user = User.objects.create_user('shopper', 's@example.com', 'pw')
        self.client.force_login(user)
        self.set_session(cart=self.cart, checkout_pid=PID)
        retrieve.return_value = make_intent(cart=self.cart)

        self.place_order(**{'save-info': 'on'})

        order = Order.objects.get()
        self.assertEqual(order.user_profile, user.userprofile)
        user.userprofile.refresh_from_db()
        self.assertEqual(user.userprofile.default_postcode, 'TE1 1ST')

    @patch('stripe.PaymentIntent.retrieve')
    def test_order_by_user_without_profile_is_linked_to_new_profile(
            self, retrieve):
        user = User.objects.create_user('old', 'o@example.com', 'pw')
        UserProfile.objects.filter(user=user).delete()
        self.client.force_login(user)
        self.set_session(cart=self.cart, checkout_pid=PID)
        retrieve.return_value = make_intent(cart=self.cart)

        self.place_order()

        self.assertEqual(Order.objects.get().user_profile,
                         UserProfile.objects.get(user=user))

    @patch('stripe.PaymentIntent.retrieve')
    def test_unticked_save_info_leaves_profile(self, retrieve):
        user = User.objects.create_user('shopper', 's@example.com', 'pw')
        self.client.force_login(user)
        self.set_session(cart=self.cart, checkout_pid=PID)
        retrieve.return_value = make_intent(cart=self.cart)

        self.place_order()

        user.userprofile.refresh_from_db()
        self.assertIsNone(user.userprofile.default_postcode)

    @patch('stripe.PaymentIntent.retrieve')
    def test_amount_mismatch_is_logged_but_order_kept(self, retrieve):
        retrieve.return_value = make_intent(amount=1500, cart=self.cart)
        with self.assertLogs('checkout.services', level='ERROR') as logs:
            self.place_order()
        self.assertTrue(Order.objects.exists())
        self.assertIn('differs from the £15', logs.output[0])

    @patch('stripe.PaymentIntent.retrieve')
    def test_stock_ran_out_after_payment_keeps_order_and_alerts(self, retrieve):
        retrieve.return_value = make_intent(cart=self.cart)
        Product.objects.filter(pk=self.product.pk).update(stock=1)

        with self.assertLogs('checkout.services', level='ERROR'):
            self.place_order()

        self.assertTrue(Order.objects.exists())  # paid order is never lost
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)
        owner_email = next(m for m in mail.outbox if m.to == ['owner@example.com'])
        self.assertIn('ACTION NEEDED', owner_email.body)

    @patch('checkout.services.send_mail',
           side_effect=smtplib.SMTPException('mail down'))
    @patch('stripe.PaymentIntent.retrieve')
    def test_email_failure_does_not_lose_order(self, retrieve, _send_mail):
        retrieve.return_value = make_intent(cart=self.cart)
        with self.assertLogs('checkout.services', level='ERROR'):
            response = self.place_order()
        order = Order.objects.get()
        self.assertRedirects(
            response, reverse('checkout_success', args=[order.order_number]),
            fetch_redirect_response=False)

    @patch('stripe.PaymentIntent.retrieve')
    def test_paid_intent_without_cart_tells_customer_to_contact(self, retrieve):
        retrieve.return_value = make_intent(cart=None)
        response = self.place_order()
        self.assertRedirects(response, reverse('view_cart'),
                             fetch_redirect_response=False)
        self.assertFalse(Order.objects.exists())


@stripe_settings
class CheckoutSuccessAccessTests(PaymentTestCase):
    """ The confirmation page shows personal details (SEC6). """

    def setUp(self):
        super().setUp()
        self.order = Order.objects.create(
            stripe_pid=PID, full_name='Test Shopper', email='b@example.com',
            phone_number='1', street_address1='1 Test Street',
            town_or_city='T', postcode='P',
        )
        self.url = reverse('checkout_success', args=[self.order.order_number])

    def test_session_that_placed_the_order_can_view(self):
        self.set_session(recent_orders=[self.order.order_number])
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_anyone_else_gets_404(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_logged_in_owner_can_view(self):
        user = User.objects.create_user('owner', 'o@example.com', 'pw')
        self.order.user_profile = user.userprofile
        self.order.save()
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_other_user_cannot_view_or_claim_the_order(self):
        intruder = User.objects.create_user('intruder', 'i@example.com', 'pw')
        self.client.force_login(intruder)

        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.user_profile)


@stripe_settings
class WebhookTests(PaymentTestCase):
    """ The Stripe webhook (T1, COR1, COR2, COR8, PERF1, SEC7). """

    def post_webhook(self, signature='t=1,v1=fake'):
        headers = {'HTTP_STRIPE_SIGNATURE': signature} if signature else {}
        return self.client.post(reverse('webhook'), data=b'{}',
                                content_type='application/json', **headers)

    def succeeded_event(self, **intent_kwargs):
        return stripe.Event.construct_from({
            'id': 'evt_1', 'object': 'event',
            'type': 'payment_intent.succeeded',
            'data': {'object': intent_data(**intent_kwargs)},
        }, KEY)

    def test_missing_signature_header_returns_400(self):
        self.assertEqual(self.post_webhook(signature=None).status_code, 400)

    @patch('stripe.Webhook.construct_event',
           side_effect=stripe.error.SignatureVerificationError(
               'secret detail xyz', 'sig'))
    def test_bad_signature_returns_400_without_details(self, _construct):
        response = self.post_webhook()
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(b'secret detail xyz', response.content)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_creates_order_when_browser_never_returned(self, construct, retrieve):
        construct.return_value = self.succeeded_event(cart=self.cart)
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)

        response = self.post_webhook()

        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.email, 'buyer@example.com')
        self.assertEqual(order.street_address1, '1 Test Street')
        self.assertEqual(order.postcode, 'TE1 1ST')
        self.assertEqual(order.grand_total, Decimal('20.00'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(len(mail.outbox), 2)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_existing_order_is_not_duplicated_or_re_emailed(self, construct, retrieve):
        get_or_create_order(make_intent(cart=self.cart), {
            k: v for k, v in FORM_DATA.items() if k != 'client_secret'})
        mail.outbox.clear()
        construct.return_value = self.succeeded_event(cart=self.cart)

        response = self.post_webhook()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 0)
        retrieve.assert_not_called()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_stripe_retries_are_idempotent(self, construct, retrieve):
        construct.return_value = self.succeeded_event(cart=self.cart)
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)

        self.post_webhook()
        self.post_webhook()
        self.post_webhook()

        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 2)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_save_info_false_does_not_overwrite_profile(self, construct, retrieve):
        user = User.objects.create_user('shopper', 's@example.com', 'pw')
        construct.return_value = self.succeeded_event(
            cart=self.cart, save_info='false', user_id=str(user.pk))
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)

        self.post_webhook()

        user.userprofile.refresh_from_db()
        self.assertIsNone(user.userprofile.default_postcode)
        self.assertEqual(Order.objects.get().user_profile, user.userprofile)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_save_info_true_updates_profile(self, construct, retrieve):
        user = User.objects.create_user('shopper', 's@example.com', 'pw')
        construct.return_value = self.succeeded_event(
            cart=self.cart, save_info='true', user_id=str(user.pk))
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)

        self.post_webhook()

        user.userprofile.refresh_from_db()
        self.assertEqual(user.userprofile.default_postcode, 'TE1 1ST')

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_user_without_profile_gets_one(self, construct, retrieve):
        user = User.objects.create_user('old', 'o@example.com', 'pw')
        UserProfile.objects.filter(user=user).delete()
        construct.return_value = self.succeeded_event(
            cart=self.cart, save_info='true', user_id=str(user.pk))
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)

        self.post_webhook()

        profile = UserProfile.objects.get(user=user)
        self.assertEqual(Order.objects.get().user_profile, profile)
        self.assertEqual(profile.default_postcode, 'TE1 1ST')

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_unknown_user_does_not_crash(self, construct, retrieve):
        construct.return_value = self.succeeded_event(
            cart=self.cart, save_info='true', user_id='99999')
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)

        self.assertEqual(self.post_webhook().status_code, 200)
        self.assertIsNone(Order.objects.get().user_profile)

    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_paid_without_cart_alerts_owner(self, construct, retrieve):
        construct.return_value = self.succeeded_event(cart=None)
        retrieve.return_value = make_intent(with_charge=True)

        with self.assertLogs('checkout.services', level='ERROR'):
            response = self.post_webhook()

        self.assertEqual(response.status_code, 200)  # retrying can't help
        self.assertFalse(Order.objects.exists())
        self.assertEqual(mail.outbox[0].to, ['owner@example.com'])
        self.assertIn('could not be created', mail.outbox[0].subject)

    @patch('checkout.webhook_handler.get_or_create_order',
           side_effect=RuntimeError('database down'))
    @patch('stripe.PaymentIntent.retrieve')
    @patch('stripe.Webhook.construct_event')
    def test_unexpected_error_returns_500_so_stripe_retries(
            self, construct, retrieve, _create):
        construct.return_value = self.succeeded_event(cart=self.cart)
        retrieve.return_value = make_intent(cart=self.cart, with_charge=True)
        with self.assertLogs('checkout.webhook_handler', level='ERROR'):
            response = self.post_webhook()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(b'database down', response.content)

    @patch('stripe.PaymentIntent.retrieve',
           side_effect=stripe.error.APIConnectionError('down'))
    @patch('stripe.Webhook.construct_event')
    def test_stripe_unreachable_returns_500_so_stripe_retries(
            self, construct, _retrieve):
        construct.return_value = self.succeeded_event(cart=self.cart)
        with self.assertLogs('checkout.webhook_handler', level='ERROR'):
            self.assertEqual(self.post_webhook().status_code, 500)

    @patch('stripe.Webhook.construct_event')
    def test_payment_failed_and_unknown_events_return_200(self, construct):
        for event_type in ['payment_intent.payment_failed', 'charge.refunded']:
            construct.return_value = stripe.Event.construct_from({
                'id': 'evt_x', 'object': 'event', 'type': event_type,
                'data': {'object': {}},
            }, KEY)
            self.assertEqual(self.post_webhook().status_code, 200)


class OrderCreationIntegrityTests(PaymentTestCase):
    """ One order per payment, even under a race (DB3, DB4). """

    def details(self):
        return {k: v for k, v in FORM_DATA.items() if k != 'client_secret'}

    def test_database_refuses_a_second_order_for_one_payment(self):
        Order.objects.create(stripe_pid=PID, **self.details())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(stripe_pid=PID, **self.details())

    def test_blank_stripe_pid_may_repeat(self):
        Order.objects.create(**self.details())
        Order.objects.create(**self.details())
        self.assertEqual(Order.objects.count(), 2)

    @stripe_settings
    def test_race_loser_gets_the_winners_order(self):
        """
        Both paths saw "no order yet", both tried to create it. The loser
        hits the unique constraint and must return the existing order with
        its own stock changes rolled back.
        """
        winner, _ = get_or_create_order(make_intent(cart=self.cart), self.details())
        mail.outbox.clear()

        real_filter = Order.objects.filter
        with patch.object(Order.objects, 'filter') as fake_filter:
            fake_filter.return_value.first.return_value = None  # "no order yet"
            loser, created = get_or_create_order(
                make_intent(cart=self.cart), self.details())

        self.assertFalse(created)
        self.assertEqual(loser.pk, winner.pk)
        self.assertEqual(real_filter(stripe_pid=PID).count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)  # decremented once only
        self.assertEqual(len(mail.outbox), 0)

    @stripe_settings
    def test_products_loaded_once_and_line_items_inserted_once(self):
        other = Product.objects.create(
            name='Memo Block', description='x', price=Decimal('5.00'), stock=5)
        cart = {str(self.product.id): 1, str(other.id): 2}

        with CaptureQueriesContext(connection) as ctx:
            order, _ = get_or_create_order(
                make_intent(amount=2000, cart=cart), self.details())

        sql = [q['sql'] for q in ctx.captured_queries]
        product_selects = [s for s in sql if s.startswith('SELECT')
                           and 'FROM "products_product"' in s]
        line_item_inserts = [s for s in sql
                             if s.startswith('INSERT INTO "checkout_orderlineitem"')]
        self.assertEqual(len(product_selects), 1)
        self.assertEqual(len(line_item_inserts), 1)
        self.assertEqual(order.grand_total, Decimal('20.00'))


class ServiceInputValidationTests(TestCase):
    """ Malformed payment ids and tampered carts are rejected. """

    def test_payment_intent_id_only_accepts_client_secrets(self):
        from checkout.services import payment_intent_id
        for bad in ['', None, 'pi_123', 'abc_secret_x', 'cus_1_secret_x']:
            with self.subTest(value=bad):
                self.assertIsNone(payment_intent_id(bad))
        self.assertEqual(payment_intent_id('pi_123_secret_abc'), 'pi_123')

    def test_parse_cart_rejects_tampered_input(self):
        from checkout.services import CartError, parse_cart
        bad_carts = [
            'not json', '{', json.dumps([1, 2]), {},
            {'abc': 1}, {'1': 0}, {'1': -2}, {'1': True}, {'1': '2'}, {'1': 1.5},
        ]
        for cart in bad_carts:
            with self.subTest(cart=cart):
                with self.assertRaises(CartError):
                    parse_cart(cart)
        self.assertEqual(parse_cart('{"5": 2}'), {'5': 2})


@stripe_settings
class PaidOrderEdgeCaseTests(PaymentTestCase):
    """ After payment, unusual situations must never lose the order. """

    def details(self):
        return {k: v for k, v in FORM_DATA.items() if k != 'client_secret'}

    def test_product_deleted_after_payment_still_creates_order_and_alerts(self):
        gone = Product.objects.create(
            name='Gone soon', description='x', price=Decimal('5.00'), stock=5)
        gone_id = gone.id
        cart = {str(self.product.id): 1, str(gone_id): 1}
        gone.delete()  # never ordered, so a hard delete is allowed

        with self.assertLogs('checkout.services', level='ERROR'):
            order, created = get_or_create_order(
                make_intent(amount=1500, cart=cart), self.details())

        self.assertTrue(created)
        self.assertEqual(order.lineitems.count(), 1)  # the product that still exists
        owner_email = next(m for m in mail.outbox if m.to == ['owner@example.com'])
        self.assertIn(f'product #{gone_id} no longer exists', owner_email.body)

    def test_owner_alert_email_failure_is_logged(self):
        from checkout.services import alert_owner
        with patch('checkout.services.send_mail',
                   side_effect=smtplib.SMTPException('mail down')), \
                self.assertLogs('checkout.services', level='ERROR') as logs:
            alert_owner('Test subject', 'Test body')
        self.assertTrue(any('Could not send owner alert' in line for line in logs.output))


@stripe_settings
class CheckoutPageExtraTests(PaymentTestCase):
    """ Remaining checkout page paths. """

    def test_empty_cart_redirects_to_products(self):
        response = self.client.get(reverse('checkout'))
        self.assertRedirects(response, reverse('products'), fetch_redirect_response=False)

    @patch('stripe.PaymentIntent.create')
    def test_logged_in_customer_gets_saved_details_prefilled(self, create):
        create.return_value = make_intent(status='requires_payment_method')
        user = User.objects.create_user(
            'shopper', 'shopper@example.com', 'pw', first_name='Sue', last_name='Buyer')
        profile = user.userprofile
        profile.default_postcode = 'W10 6QH'
        profile.default_town_or_city = 'London'
        profile.save()
        self.client.force_login(user)
        self.set_session(cart=self.cart)

        form = self.client.get(reverse('checkout')).context['order_form']

        self.assertEqual(form.initial['full_name'], 'Sue Buyer')
        self.assertEqual(form.initial['email'], 'shopper@example.com')
        self.assertEqual(form.initial['postcode'], 'W10 6QH')
        self.assertEqual(form.initial['town_or_city'], 'London')

    @override_settings(STRIPE_PUBLIC_KEY='')
    @patch('stripe.PaymentIntent.create')
    def test_missing_public_key_shows_warning(self, create):
        create.return_value = make_intent(status='requires_payment_method')
        self.set_session(cart=self.cart)
        response = self.client.get(reverse('checkout'))
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any('Stripe public key is missing' in m for m in messages))

    @patch('stripe.PaymentIntent.create')
    def test_checkout_page_shows_labels_and_required_markers(self, create):
        create.return_value = make_intent(status='requires_payment_method')
        self.set_session(cart=self.cart)
        response = self.client.get(reverse('checkout'))
        for field in ['full_name', 'email', 'phone_number', 'street_address1',
                      'street_address2', 'town_or_city', 'postcode', 'county']:
            with self.subTest(field=field):
                self.assertContains(response, f'for="id_{field}" class="form-label')
        self.assertContains(response, 'autocomplete="postal-code"')
        self.assertContains(response, 'asteriskField')  # required fields marked
