from decimal import Decimal
from django.contrib.auth.models import User
from django.db import connection
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from .forms import OrderForm
from .models import Order, OrderLineItem
from products.models import Product


class TestOrderForm(TestCase):
    """
    Test the validation of the OrderForm fields.
    """

    def test_valid_form(self):
        """ Test that a fully populated form is valid. """
        form = OrderForm({
            'full_name': 'Test User',
            'email': 'test@example.com',
            'phone_number': '1234567890',
            'street_address1': '123 Test Street',
            'street_address2': '',
            'town_or_city': 'Test City',
            'postcode': 'TE1 1ST',
            'county': '',
        })
        self.assertTrue(form.is_valid())

    def test_optional_fields_not_required(self):
        """ Test that street_address2 and county are optional. """
        form = OrderForm({
            'full_name': 'Test User',
            'email': 'test@example.com',
            'phone_number': '1234567890',
            'street_address1': '123 Test Street',
            'town_or_city': 'Test City',
            'postcode': 'TE1 1ST',
        })
        self.assertTrue(form.is_valid())

    def test_autofocus_on_full_name(self):
        """ Test that autofocus is set on the full_name field. """
        form = OrderForm()
        self.assertTrue(form.fields['full_name'].widget.attrs.get('autofocus'))

    def test_required_fields(self):
        """ Each required delivery field is rejected when blank, and only those. """
        required = ['full_name', 'email', 'phone_number', 'postcode',
                    'town_or_city', 'street_address1']
        form = OrderForm({})
        self.assertFalse(form.is_valid())
        for field in required:
            with self.subTest(field=field):
                self.assertEqual(form.errors[field], ['This field is required.'])
        self.assertEqual(set(form.errors), set(required))

    def test_fields_have_visible_labels(self):
        """ Every field has a real label (A1), not just a placeholder. """
        form = OrderForm()
        expected = {
            'full_name': 'Full Name', 'email': 'Email Address',
            'phone_number': 'Phone Number', 'street_address1': 'Street Address 1',
            'street_address2': 'Street Address 2', 'town_or_city': 'Town or City',
            'postcode': 'Postal Code', 'county': 'County, State or Locality',
        }
        self.assertEqual({name: f.label for name, f in form.fields.items()}, expected)
        for name, field in form.fields.items():
            with self.subTest(field=name):
                self.assertNotIn('placeholder', field.widget.attrs)

    def test_fields_have_autocomplete_hints(self):
        """ Browsers can autofill the delivery details (WCAG 1.3.5). """
        attrs = {n: f.widget.attrs.get('autocomplete') for n, f in OrderForm().fields.items()}
        self.assertEqual(attrs['full_name'], 'name')
        self.assertEqual(attrs['email'], 'email')
        self.assertEqual(attrs['postcode'], 'postal-code')
        self.assertTrue(all(attrs.values()))


@override_settings(STRIPE_SECRET_KEY='sk_test_fake')
class TestCheckoutView(TestCase):
    """ Test the checkout view. """

    def setUp(self):
        self.product = Product.objects.create(
            name='Test Product',
            description='Test',
            price=10.00,
            stock=5,
        )
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

    def test_invalid_form_post_redirects_not_500(self):
        """ Test that a POST with an invalid form redirects to checkout rather than crashing. """
        response = self.client.post(reverse('checkout'), {
            'full_name': '',
            'client_secret': 'pi_test_secret_key',
        })
        # Don't follow the redirect: loading the checkout page would create
        # a real Stripe PaymentIntent (tests must never call Stripe).
        self.assertRedirects(
            response, reverse('checkout'), fetch_redirect_response=False
        )


class TestOrderModel(TestCase):
    """ Test the Order model. """

    def test_order_number_generated_on_save(self):
        """ Test that order number is auto-generated on first save. """
        order = Order.objects.create(
            full_name='Test User',
            email='test@example.com',
            phone_number='1234567890',
            street_address1='123 Street',
            town_or_city='Test City',
            postcode='TE1 1ST',
        )
        self.assertTrue(order.order_number)
        self.assertEqual(len(order.order_number), 32)

    def test_order_number_not_overwritten(self):
        """ Test that saving again does not change the order number. """
        order = Order.objects.create(
            full_name='Test User',
            email='test@example.com',
            phone_number='1234567890',
            street_address1='123 Street',
            town_or_city='Test City',
            postcode='TE1 1ST',
        )
        original_number = order.order_number
        order.full_name = 'Updated Name'
        order.save()
        self.assertEqual(order.order_number, original_number)

    def test_order_str(self):
        """ Test the string representation of an order. """
        order = Order.objects.create(
            full_name='Test User',
            email='test@example.com',
            phone_number='1234567890',
            street_address1='123 Street',
            town_or_city='Test City',
            postcode='TE1 1ST',
        )
        self.assertEqual(str(order), order.order_number)

    def test_update_total(self):
        """ Test that update_total correctly calculates grand total. """
        order = Order.objects.create(
            full_name='Test User',
            email='test@example.com',
            phone_number='1234567890',
            street_address1='123 Street',
            town_or_city='Test City',
            postcode='TE1 1ST',
        )
        product = Product.objects.create(
            name='Test Product',
            description='Test',
            price=10.00,
            stock=10,
        )
        OrderLineItem.objects.create(order=order, product=product, quantity=3)
        order.refresh_from_db()
        self.assertEqual(order.grand_total, 30.00)


class TestOrderLineItemModel(TestCase):
    """ Test the OrderLineItem model. """

    def setUp(self):
        self.order = Order.objects.create(
            full_name='Test User',
            email='test@example.com',
            phone_number='1234567890',
            street_address1='123 Street',
            town_or_city='Test City',
            postcode='TE1 1ST',
        )
        self.product = Product.objects.create(
            name='Test Product',
            description='Test',
            price=15.00,
            stock=10,
        )

    def test_lineitem_total_calculated_on_save(self):
        """ Test that lineitem_total is set correctly on save. """
        item = OrderLineItem.objects.create(
            order=self.order, product=self.product, quantity=2
        )
        self.assertEqual(item.lineitem_total, 30.00)

    def test_lineitem_str(self):
        """ Test the string representation of a line item. """
        item = OrderLineItem.objects.create(
            order=self.order, product=self.product, quantity=1
        )
        self.assertIn(self.product.name, str(item))
        self.assertIn(self.order.order_number, str(item))

    def test_signal_updates_order_total_on_delete(self):
        """ Test that deleting a line item updates the order total. """
        item = OrderLineItem.objects.create(
            order=self.order, product=self.product, quantity=2
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.grand_total, 30.00)
        item.delete()
        self.order.refresh_from_db()
        self.assertEqual(self.order.grand_total, 0)


class TestOrderHistoryIntegrity(TestCase):
    """
    Past orders must not change when products are edited or removed.
    """

    def setUp(self):
        self.order = Order.objects.create(
            full_name='Test User',
            email='test@example.com',
            phone_number='1234567890',
            street_address1='1 First Street',
            street_address2='Flat 2',
            town_or_city='Test City',
            postcode='TE1 1ST',
        )
        self.product = Product.objects.create(
            name='Floral Board', description='x', price=Decimal('24.50'), stock=10,
        )
        self.item = OrderLineItem.objects.create(
            order=self.order, product=self.product, quantity=2,
        )

    def test_name_and_price_are_snapshotted(self):
        self.assertEqual(self.item.product_name, 'Floral Board')
        self.assertEqual(self.item.unit_price, Decimal('24.50'))
        self.assertEqual(self.item.lineitem_total, Decimal('49.00'))

    def test_editing_product_does_not_change_past_line_items(self):
        self.product.name = 'Renamed Board'
        self.product.price = Decimal('99.00')
        self.product.save()

        # Re-saving the line item (e.g. in the admin) keeps the snapshot.
        item = OrderLineItem.objects.get(pk=self.item.pk)
        item.save()
        item.refresh_from_db()
        self.order.refresh_from_db()

        self.assertEqual(item.product_name, 'Floral Board')
        self.assertEqual(item.unit_price, Decimal('24.50'))
        self.assertEqual(item.lineitem_total, Decimal('49.00'))
        self.assertEqual(self.order.grand_total, Decimal('49.00'))

    def test_ordered_product_cannot_be_hard_deleted(self):
        with self.assertRaises(ProtectedError):
            self.product.delete()
        self.assertTrue(OrderLineItem.objects.filter(pk=self.item.pk).exists())

    def test_soft_deleting_product_keeps_order_intact(self):
        superuser = User.objects.create_superuser('admin', 'a@example.com', 'pw')
        self.client.force_login(superuser)
        self.client.post(reverse('delete_product', args=[self.product.id]))

        self.order.refresh_from_db()
        self.assertTrue(OrderLineItem.objects.filter(pk=self.item.pk).exists())
        self.assertEqual(self.order.grand_total, Decimal('49.00'))

    def test_confirmation_page_shows_snapshot_and_address_2(self):
        self.product.name = 'Renamed Board'
        self.product.price = Decimal('99.00')
        self.product.save()

        # View it as the customer who placed it (see SEC6 access rules).
        session = self.client.session
        session['recent_orders'] = [self.order.order_number]
        session.save()

        response = self.client.get(
            reverse('checkout_success', args=[self.order.order_number])
        )
        self.assertContains(response, 'Floral Board')
        self.assertContains(response, '2 @ £24.50 each')
        self.assertNotContains(response, 'Renamed Board')
        # Address 2 row shows street_address2, not street_address1 twice.
        self.assertContains(response, 'Flat 2')
        self.assertContains(response, '1 First Street', count=1)

    def test_orders_are_newest_first(self):
        newer = Order.objects.create(
            full_name='Later', email='l@example.com', phone_number='1',
            street_address1='x', town_or_city='x', postcode='x',
        )
        self.assertEqual(list(Order.objects.all())[0], newer)

    def test_profile_order_history_has_no_per_item_queries(self):
        """ The profile page doesn't query once per line item. """
        user = User.objects.create_user('shopper', 's@example.com', 'pw')
        self.order.user_profile = user.userprofile
        self.order.save()
        for _ in range(5):
            OrderLineItem.objects.create(
                order=self.order, product=self.product, quantity=1,
            )
        self.client.force_login(user)

        self.client.get(reverse('profile'))  # warm up session/site caches
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(reverse('profile'))
        self.assertContains(response, 'Floral Board x 1')
        product_queries = [
            q for q in ctx.captured_queries
            if 'FROM "products_product"' in q['sql']
        ]
        self.assertEqual(product_queries, [])
