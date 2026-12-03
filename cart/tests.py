from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from products.models import Product, Category
from urllib.parse import urlencode
from django.contrib import messages
from cart import user_messages as msg


class ViewCartTest(TestCase):
    def test_view_cart_page_loads(self):
        """
        Test that the view_cart page loads correctly.
        """
        response = self.client.get(reverse('view_cart'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'cart/cart.html')


class CartPageRenderingTest(TestCase):
    """ Test what the cart page shows for the items in the session. """

    def setUp(self):
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price='12.50',
            stock=10,
        )
        session = self.client.session
        session['cart'] = {str(self.product.id): 3}
        session.save()

    def test_line_subtotal_and_grand_total(self):
        """ The line subtotal and grand total use Decimal price x quantity. """
        response = self.client.get(reverse('view_cart'))
        self.assertContains(response, '<strong>£12.50</strong>')  # unit price
        self.assertContains(response, '<strong>£37.50</strong>')  # line subtotal
        self.assertContains(response, 'Grand Total: £37.50')

    def test_remove_link_uses_rendered_url(self):
        """ The remove link carries its URL from {% url %}. """
        response = self.client.get(reverse('view_cart'))
        remove_url = reverse('remove_from_cart', args=[self.product.id])
        self.assertContains(response, f'data-remove-url="{remove_url}"')

    def test_quantity_stepper_markup(self):
        """ The +/- buttons are wrapped for quantityStepper.js. """
        response = self.client.get(reverse('view_cart'))
        self.assertContains(response, 'data-quantity-stepper')
        self.assertContains(response, 'js/quantityStepper.js')
        self.assertContains(response, 'js/cartActions.js')


class CartContentsIgnoresInvalidQuantitiesTest(TestCase):
    """ Old sessions may still hold quantities below 1. """

    def test_non_positive_quantities_are_ignored(self):
        cheap = Product.objects.create(
            name='Cheap', description='x', price='20.00', stock=10,
        )
        dear = Product.objects.create(
            name='Dear', description='x', price='50.00', stock=10,
        )
        session = self.client.session
        session['cart'] = {str(dear.id): 1, str(cheap.id): -1}
        session.save()

        response = self.client.get(reverse('view_cart'))

        self.assertEqual(response.context['grand_total'], 50)
        self.assertEqual(response.context['product_count'], 1)
        self.assertEqual(len(response.context['cart_items']), 1)


class AddToCartViewTest(TestCase):
    def setUp(self):
        """
        Set up a category and a product for testing adding items to the cart.
        """
        self.category = Category.objects.create(
            name='Test Category',
            display_name='Test Category Display'
        )
        
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
            category=self.category
        )

    def test_add_to_cart(self):
        """
        Test adding a product to the cart.
        """
        item_id = self.product.id
        quantity = 2
        response = self.client.post(reverse('add_to_cart', args=[item_id]), {
            'quantity': quantity,
            'redirect_url': reverse('products')
        })

        # Check if the item was added to the cart in session
        cart = self.client.session.get('cart', {})
        self.assertIn(str(item_id), cart)
        self.assertEqual(cart[str(item_id)], quantity)

        # Check the response status code
        self.assertEqual(response.status_code, 302)

        # Check if the redirect URL is correct
        self.assertRedirects(response, reverse('products'))

        # Check if the correct message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), msg.ADDED.format(quantity=quantity, name=self.product.name))

    def test_add_to_cart_insufficient_stock(self):
        """
        Test adding a quantity of a product that exceeds the available stock.
        """
        item_id = self.product.id
        quantity = 51  # More than available stock
        response = self.client.post(reverse('add_to_cart', args=[item_id]), {
            'quantity': quantity,
            'redirect_url': reverse('products')
        })

        # Check if the item was not added to the cart in session
        cart = self.client.session.get('cart', {})
        self.assertNotIn(str(item_id), cart)

        # Check the response status code
        self.assertEqual(response.status_code, 302)

        # Check if the correct message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn(f'Error: {self.product.name} has only {self.product.stock} units left.', str(messages[0]))

    def test_add_to_cart_existing_item(self):
        """
        Test adding additional quantity of an existing item in the cart.
        """
        item_id = self.product.id
        initial_quantity = 5
        additional_quantity = 3

        # Add initial quantity to the cart
        self.client.post(reverse('add_to_cart', args=[item_id]), {
            'quantity': initial_quantity,
            'redirect_url': reverse('products')
        })

        # Add additional quantity to the cart
        response = self.client.post(reverse('add_to_cart', args=[item_id]), {
            'quantity': additional_quantity,
            'redirect_url': reverse('products')
        })

        # Check if the item quantity in the cart is updated correctly
        cart = self.client.session.get('cart', {})
        self.assertIn(str(item_id), cart)
        self.assertEqual(cart[str(item_id)], initial_quantity + additional_quantity)

        # Check if the correct message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 2)
        self.assertEqual(str(messages[1]), msg.ADDED.format(quantity=additional_quantity, name=self.product.name))


class AddToCartInvalidQuantityTest(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
        )

    def test_non_numeric_quantity_redirects(self):
        """ Test that a non-numeric quantity redirects rather than raising a 500. """
        response = self.client.post(reverse('add_to_cart', args=[self.product.id]), {
            'quantity': 'abc',
            'redirect_url': reverse('products'),
        })
        self.assertEqual(response.status_code, 302)

    def test_missing_quantity_redirects(self):
        """ Test that a missing quantity field redirects rather than raising a 500. """
        response = self.client.post(reverse('add_to_cart', args=[self.product.id]), {
            'redirect_url': reverse('products'),
        })
        self.assertEqual(response.status_code, 302)

    def _post_quantity(self, quantity):
        return self.client.post(reverse('add_to_cart', args=[self.product.id]), {
            'quantity': quantity,
            'redirect_url': reverse('products'),
        })

    def test_zero_quantity_is_rejected(self):
        """ A quantity of 0 is not added to the cart. """
        response = self._post_quantity(0)
        self.assertNotIn(str(self.product.id), self.client.session.get('cart', {}))
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(str(messages[0]), msg.QUANTITY_TOO_LOW)

    def test_negative_quantity_is_rejected(self):
        """ A negative quantity is not added (it would lower the total). """
        response = self._post_quantity(-1)
        self.assertNotIn(str(self.product.id), self.client.session.get('cart', {}))
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(str(messages[0]), msg.QUANTITY_TOO_LOW)

    def test_negative_quantity_does_not_reduce_existing_item(self):
        """ A negative quantity cannot shrink an item already in the cart. """
        session = self.client.session
        session['cart'] = {str(self.product.id): 3}
        session.save()

        self._post_quantity(-2)

        self.assertEqual(self.client.session['cart'][str(self.product.id)], 3)


class AddToCartRedirectTest(TestCase):
    """ redirect_url may only send the shopper somewhere on this site. """

    def setUp(self):
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
        )

    def _post_redirect(self, redirect_url):
        return self.client.post(reverse('add_to_cart', args=[self.product.id]), {
            'quantity': 1,
            'redirect_url': redirect_url,
        })

    def test_same_site_path_is_followed(self):
        url = reverse('product_detail', args=[self.product.id])
        response = self._post_redirect(url)
        self.assertRedirects(response, url, fetch_redirect_response=False)

    def test_same_site_path_with_query_is_followed(self):
        url = reverse('products') + '?category=photo_frames&page=2'
        response = self._post_redirect(url)
        self.assertRedirects(response, url, fetch_redirect_response=False)

    def test_external_urls_fall_back_to_products(self):
        for url in [
            'https://evil.example.com/',
            '//evil.example.com/',
            'javascript:alert(1)',
        ]:
            with self.subTest(url=url):
                response = self._post_redirect(url)
                self.assertRedirects(
                    response, reverse('products'), fetch_redirect_response=False
                )

    def test_rejected_quantity_also_uses_safe_redirect(self):
        response = self.client.post(reverse('add_to_cart', args=[self.product.id]), {
            'quantity': -1,
            'redirect_url': 'https://evil.example.com/',
        })
        self.assertRedirects(
            response, reverse('products'), fetch_redirect_response=False
        )


class AdjustCartViewTest(TestCase):
    def setUp(self):
        """
        Set up a category and a product for testing adjusting cart quantities.
        """
        self.category = Category.objects.create(
            name='Test Category',
            display_name='Test Category Display'
        )
        
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
            category=self.category
        )

    def test_adjust_cart_valid_quantity(self):
        """
        Test adjusting quantity of a product to a valid number within available stock.
        """
        # Initial cart setup
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

        # Adjusting quantity to a valid number within available stock
        response = self.client.post(reverse('adjust_cart', args=[self.product.id]), {
            'quantity': 2
        })

        # Check if the item quantity in the cart is updated correctly
        cart = self.client.session.get('cart', {})
        self.assertEqual(cart[str(self.product.id)], 2)

        # Check the response status code
        self.assertEqual(response.status_code, 302)

        # Check if the correct message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), msg.QUANTITY_UPDATED.format(name=self.product.name, quantity=2))

    def test_adjust_cart_exceed_stock(self):
        """
        Test adjusting quantity of a product to exceed available stock.
        """
        # Initial cart setup
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

        # Adjusting quantity to exceed available stock
        response = self.client.post(reverse('adjust_cart', args=[self.product.id]), {
            'quantity': 51
        })

        # Check if the item quantity in the cart remains unchanged (should be capped at available stock)
        cart = self.client.session.get('cart', {})
        self.assertEqual(cart[str(self.product.id)], self.product.stock)

        # Check the response status code
        self.assertEqual(response.status_code, 302)

        # Check if the correct error message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertIn(f'Error: {self.product.name} has only {self.product.stock} units left.', str(messages[0]))

    def test_adjust_cart_negative_quantity(self):
        """
        Test adjusting quantity of a product to a negative number.
        """
        # Initial cart setup with a positive quantity
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

        # Adjusting quantity to a negative number
        response = self.client.post(reverse('adjust_cart', args=[self.product.id]), {
            'quantity': -1
        })

        # Check if the correct error message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), msg.QUANTITY_TOO_LOW)
        # The existing quantity is left alone.
        self.assertEqual(self.client.session['cart'], {str(self.product.id): 1})

    def test_adjust_cart_zero_quantity(self):
        """
        Test adjusting quantity of a product to zero.
        """
        # Initial cart setup with a positive quantity
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

        # Adjusting quantity to zero
        response = self.client.post(reverse('adjust_cart', args=[self.product.id]), {
            'quantity': 0
        })

        # Check if the correct error message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), msg.QUANTITY_TOO_LOW)
        # The existing quantity is left alone.
        self.assertEqual(self.client.session['cart'], {str(self.product.id): 1})


class AdjustCartInvalidQuantityTest(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
        )
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

    def test_non_numeric_quantity_redirects(self):
        """ Test that a non-numeric quantity redirects rather than raising a 500. """
        response = self.client.post(reverse('adjust_cart', args=[self.product.id]), {
            'quantity': 'abc',
        })
        self.assertEqual(response.status_code, 302)

    def test_missing_quantity_redirects(self):
        """ Test that a missing quantity field redirects rather than raising a 500. """
        response = self.client.post(reverse('adjust_cart', args=[self.product.id]), {})
        self.assertEqual(response.status_code, 302)


class RemoveFromCartViewTest(TestCase):
    def setUp(self):
        """
        Set up a category and a product for testing removing items from the cart.
        """
        self.category = Category.objects.create(
            name='Test Category',
            display_name='Test Category Display'
        )
        
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
            category=self.category
        )


    def test_remove_from_cart_success(self):
        """
        Test removing a product from the cart when it exists in the cart.
        """
        session = self.client.session
        session['cart'] = {str(self.product.id): 1}
        session.save()

        response = self.client.post(reverse('remove_from_cart', args=[self.product.id]))

        # Check if the response status code is 200 when product is successfully removed
        self.assertEqual(response.status_code, 200)

        # Check if the correct message was added
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(str(messages[0]), msg.REMOVED.format(name=self.product.name))

    def test_remove_item_not_in_cart(self):
        """
        Test removing a product that is not in the cart.
        """
        # Clear the cart
        session = self.client.session
        session['cart'] = {}
        session.save()

        response = self.client.post(reverse('remove_from_cart', args=[self.product.id]))
        self.assertEqual(response.status_code, 200)
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(str(messages[0]), msg.NOT_IN_CART.format(name=self.product.name))


class AddToCartWithQueryParamsTest(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Test Product',
            description='Test description',
            price=10.00,
            stock=50,
        )

    def test_add_to_cart_returns_to_the_same_search_and_page(self):
        """
        The products page sends its full path as redirect_url, so the
        shopper lands back on the same search, category, sort and page.
        """
        page = reverse('products') + '?q=pens+%26+pencils&sort=price&page=2'
        response = self.client.post(
            reverse('add_to_cart', args=[self.product.id]),
            {'quantity': 1, 'redirect_url': page}
        )
        self.assertRedirects(response, page, fetch_redirect_response=False)

    def test_add_to_cart_existing_item_exceeds_stock(self):
        """
        Test adding to existing cart item when total would exceed stock.
        """
        session = self.client.session
        session['cart'] = {str(self.product.id): 48}
        session.save()

        response = self.client.post(reverse('add_to_cart', args=[self.product.id]), {
            'quantity': 5,
            'redirect_url': reverse('products')
        })

        messages = list(get_messages(response.wsgi_request))
        self.assertIn('only', str(messages[0]))

class RemoveFromCartEdgeCaseTests(TestCase):
    """ T3: error paths for removing items. """

    def test_item_whose_product_no_longer_exists_can_be_removed(self):
        session = self.client.session
        session['cart'] = {'999999': 2}
        session.save()

        response = self.client.post(reverse('remove_from_cart', args=['999999']))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session['cart'], {})
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertEqual(messages, [msg.REMOVED.format(name='That item')])

    def test_get_does_not_remove(self):
        product = Product.objects.create(name='P', description='x', price=5, stock=1)
        session = self.client.session
        session['cart'] = {str(product.id): 1}
        session.save()

        response = self.client.get(reverse('remove_from_cart', args=[product.id]))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(self.client.session['cart'], {str(product.id): 1})
