from decimal import Decimal
from unittest.mock import patch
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

    def test_labels_are_removed(self):
        """ Test that all field labels are set to False. """
        form = OrderForm()
        for field in form.fields:
            self.assertFalse(form.fields[field].label)

    def test_autofocus_on_full_name(self):
        """ Test that autofocus is set on the full_name field. """
        form = OrderForm()
        self.assertTrue(form.fields['full_name'].widget.attrs.get('autofocus'))

    def test_required_fields_have_asterisk_in_placeholder(self):
        """ Test that required fields show * in their placeholder. """
        form = OrderForm()
        for field_name, field in form.fields.items():
            placeholder = form.fields[field_name].widget.attrs.get('placeholder', '')
            if field.required:
                self.assertIn('*', placeholder)
            else:
                self.assertNotIn('*', placeholder)

    def test_full_name_required(self):
        """
        Test that the 'full_name' field in OrderForm is required.
        """
        form = OrderForm({'full_name': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('full_name', form.errors.keys())
        self.assertEqual(
            form.errors['full_name'][0], 'This field is required.'
        )

    def test_email_required(self):
        """
        Test that the 'email' field in OrderForm is required.
        """
        form = OrderForm({'email': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors.keys())
        self.assertEqual(
            form.errors['email'][0], 'This field is required.'
        )

    def test_phone_number_required(self):
        """
        Test that the 'phone_number' field in OrderForm is required.
        """
        form = OrderForm({'phone_number': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('phone_number', form.errors.keys())
        self.assertEqual(
            form.errors['phone_number'][0], 'This field is required.'
        )

    def test_postcode_required(self):
        """
        Test that the 'postcode' field in OrderForm is required.
        """
        form = OrderForm({'postcode': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('postcode', form.errors.keys())
        self.assertEqual(
            form.errors['postcode'][0], 'This field is required.'
        )
    
    def test_town_or_city_required(self):
        """
        Test that the 'town_or_city' field in OrderForm is required.
        """
        form = OrderForm({'town_or_city': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('town_or_city', form.errors.keys())
        self.assertEqual(
            form.errors['town_or_city'][0], 'This field is required.'
        )

    def test_street_address1_required(self):
        """
        Test that the 'street_address1' field in OrderForm is required.
        """
        form = OrderForm({'street_address1': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('street_address1', form.errors.keys())
        self.assertEqual(
            form.errors['street_address1'][0], 'This field is required.'
        )


@override_settings(STRIPE_SECRET_KEY='sk_test_fake')
class TestCacheCheckoutData(TestCase):
    """ Test the cache_checkout_data view. """

    def test_get_request_not_allowed(self):
        """ Test that GET requests are rejected (view requires POST). """
        response = self.client.get(reverse('cache_checkout_data'))
        self.assertEqual(response.status_code, 405)

    @patch('checkout.views.stripe.PaymentIntent.modify')
    def test_valid_post_returns_200(self, mock_modify):
        """ Test that a valid POST with client_secret returns 200. """
        session = self.client.session
        session['cart'] = {'1': 2}
        session.save()

        response = self.client.post(reverse('cache_checkout_data'), {
            'client_secret': 'pi_test_secret_key',
            'save_info': 'true',
        })

        self.assertEqual(response.status_code, 200)
        mock_modify.assert_called_once()

    @patch('checkout.views.stripe.PaymentIntent.modify', side_effect=Exception('Stripe error'))
    def test_stripe_error_returns_400(self, mock_modify):
        """ Test that a Stripe exception returns 400. """
        response = self.client.post(reverse('cache_checkout_data'), {
            'client_secret': 'pi_test_secret_key',
            'save_info': 'true',
        })
        self.assertEqual(response.status_code, 400)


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
        self.assertRedirects(response, reverse('checkout'))


class TestCheckoutStockHandling(TestCase):
    """ Test race-safe stock decrement and oversell protection in checkout. """

    def _valid_form_data(self, client_secret='pi_test_secret_key'):
        """ Return a complete, valid OrderForm payload plus client_secret. """
        return {
            'full_name': 'Test User',
            'email': 'test@example.com',
            'phone_number': '1234567890',
            'street_address1': '123 Test Street',
            'street_address2': '',
            'town_or_city': 'Test City',
            'postcode': 'TE1 1ST',
            'county': '',
            'client_secret': client_secret,
        }

    def _set_cart(self, cart):
        """ Seed the session cart. """
        session = self.client.session
        session['cart'] = cart
        session.save()

    def test_successful_checkout_decrements_stock(self):
        """ A valid order reduces stock by the purchased quantity. """
        product = Product.objects.create(
            name='In Stock', description='x', price=10.00, stock=5,
        )
        self._set_cart({str(product.id): 2})

        response = self.client.post(
            reverse('checkout'), self._valid_form_data()
        )

        order = Order.objects.get()
        self.assertRedirects(
            response, reverse('checkout_success', args=[order.order_number])
        )
        product.refresh_from_db()
        self.assertEqual(product.stock, 3)
        self.assertEqual(order.lineitems.count(), 1)

    def test_oversell_is_blocked_and_stock_unchanged(self):
        """ Ordering more than available stock creates no order and leaves
        stock intact. """
        product = Product.objects.create(
            name='Low Stock', description='x', price=10.00, stock=2,
        )
        self._set_cart({str(product.id): 5})

        response = self.client.post(
            reverse('checkout'), self._valid_form_data()
        )

        self.assertRedirects(response, reverse('view_cart'))
        self.assertEqual(Order.objects.count(), 0)
        product.refresh_from_db()
        self.assertEqual(product.stock, 2)

    def test_oversell_rolls_back_earlier_decrements(self):
        """ If a later item oversells, an earlier item's stock decrement is
        rolled back atomically. """
        available = Product.objects.create(
            name='Available', description='x', price=10.00, stock=10,
        )
        short = Product.objects.create(
            name='Short', description='x', price=10.00, stock=1,
        )
        self._set_cart({str(available.id): 3, str(short.id): 5})

        response = self.client.post(
            reverse('checkout'), self._valid_form_data()
        )

        self.assertRedirects(response, reverse('view_cart'))
        self.assertEqual(Order.objects.count(), 0)
        available.refresh_from_db()
        short.refresh_from_db()
        self.assertEqual(available.stock, 10)
        self.assertEqual(short.stock, 1)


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


class TestCheckoutRejectsRemovedProducts(TestCase):
    """ A product removed after being added to the cart can't be bought. """

    def test_checkout_post_with_removed_product(self):
        product = Product.objects.create(
            name='Gone', description='x', price=10, stock=5, is_active=False,
        )
        session = self.client.session
        session['cart'] = {str(product.id): 1}
        session.save()

        response = self.client.post(reverse('checkout'), {
            'full_name': 'Test User',
            'email': 'test@example.com',
            'phone_number': '1234567890',
            'street_address1': '123 Test Street',
            'town_or_city': 'Test City',
            'postcode': 'TE1 1ST',
            'client_secret': 'pi_test_secret_key',
        })

        self.assertRedirects(response, reverse('view_cart'), fetch_redirect_response=False)
        self.assertFalse(OrderLineItem.objects.exists())
        product.refresh_from_db()
        self.assertEqual(product.stock, 5)