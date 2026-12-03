from django.test import TestCase, Client
from django.urls import reverse
from django.shortcuts import get_object_or_404
from django.core.paginator import Page
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from products.models import Product, Category, FakeItem
from products.forms import ProductForm


class TestProductModels(TestCase):
    """ Test the Product and Category models. """

    def test_category_str(self):
        """ Test Category __str__ returns name. """
        category = Category.objects.create(name='TestCat', display_name='Test Cat')
        self.assertEqual(str(category), 'TestCat')

    def test_category_get_display_name(self):
        """ Test Category get_display_name returns display_name. """
        category = Category.objects.create(name='TestCat', display_name='Test Cat Display')
        self.assertEqual(category.get_display_name(), 'Test Cat Display')

    def test_product_str(self):
        """ Test Product __str__ returns name. """
        product = Product.objects.create(
            name='My Product', description='Desc', price=5.00, stock=1
        )
        self.assertEqual(str(product), 'My Product')

    def test_fakeitem_str(self):
        """ Test FakeItem __str__ returns name. """
        item = FakeItem.objects.create(name='Fake Thing')
        self.assertEqual(str(item), 'Fake Thing')


class TestProductsViewWithPagination(TestCase):
    """
    Test case for the all products view with pagination.
    """
    def setUp(self):
        """
        Set up test data.
        """
        # Create categories
        category_names = [
            'Photo Albums', 'Filing Chests', 'Key Holders', 
            'Memo Blocks', 'Photo Frames', 'Other Designs', 
            "Children's", 'Linen', 'Spots and Checks', 'Florals'
        ]
        self.categories = []
        for name in category_names:
            category = Category.objects.create(name=name)
            self.categories.append(category)

        # Create 30 products for testing pagination
        for i in range(30):
            category = self.categories[i % len(self.categories)]
            product = Product.objects.create(
                category=category,
                name=f'Test Product {i}',
                description=f'Test Description {i}',
                price=10.00 + i,
                stock=10,
            )

        # URL setup
        self.client = Client()
        self.products_list_url = reverse('products')  # Use 'products' instead of 'all_products'

    def test_all_products_pagination(self):
        """
        Test that products list view returns paginated products.
        """
        # Issue a GET request to products list view
        response = self.client.get(self.products_list_url)

        # Check that the response is successful
        self.assertEqual(response.status_code, 200)

        # Check that 'products' key exists in the context
        self.assertIn('products', response.context)

        # Retrieve paginated products from the context
        products = response.context['products']

        # Verify that products is an instance of Page (paginated queryset)
        self.assertIsInstance(products, Page)

        # Verify the expected number of products per page (default paginator is 12 per page)
        self.assertEqual(len(products), 12)

        # Verify that we have 30 products in total (from setUp method)
        self.assertEqual(Product.objects.count(), 30)

        # Products are ordered by name (Product.Meta.ordering), so the
        # first page holds the first 12 names in alphabetical order.
        expected_names = sorted(f'Test Product {i}' for i in range(30))
        self.assertEqual([p.name for p in products], expected_names[:12])

        # Walking all pages returns every product exactly once (stable,
        # ordered pagination: nothing repeated or skipped).
        seen = [p.name for p in products]
        for page in (2, 3):
            response = self.client.get(f'{self.products_list_url}?page={page}')
            self.assertEqual(response.status_code, 200)
            seen += [p.name for p in response.context['products']]
        self.assertEqual(seen, expected_names)

        # Assert template used
        self.assertTemplateUsed(response, 'products/products.html')

    def test_sort_by_name_ascending(self):
        """ Test sorting products by name ascending. """
        response = self.client.get(self.products_list_url + '?sort=name&direction=asc')
        self.assertEqual(response.status_code, 200)

    def test_sort_by_name_descending(self):
        """ Test sorting products by name descending. """
        response = self.client.get(self.products_list_url + '?sort=name&direction=desc')
        self.assertEqual(response.status_code, 200)

    def test_sort_by_price(self):
        """ Test sorting products by price. """
        response = self.client.get(self.products_list_url + '?sort=price&direction=asc')
        self.assertEqual(response.status_code, 200)

    def test_filter_by_category(self):
        """ Test filtering products by category. """
        response = self.client.get(self.products_list_url + '?category=Photo+Albums')
        self.assertEqual(response.status_code, 200)
        self.assertIn('current_categories', response.context)

    def test_search_query(self):
        """ Test searching products by keyword. """
        response = self.client.get(self.products_list_url + '?q=Test+Product+0')
        self.assertEqual(response.status_code, 200)
        products = response.context['products']
        self.assertGreater(len(products), 0)

    def test_empty_search_redirects(self):
        """ Test that an empty search redirects back to products. """
        response = self.client.get(self.products_list_url + '?q=')
        self.assertRedirects(response, reverse('products'))

    def test_empty_page_returns_last_page(self):
        """ Test that requesting a page beyond range returns the last page. """
        response = self.client.get(self.products_list_url + '?page=999')
        self.assertEqual(response.status_code, 200)
        products = response.context['products']
        self.assertIsInstance(products, Page)

    def test_invalid_sort_param_returns_200(self):
        """ Test that an unrecognised sort parameter returns 200 rather than a 500. """
        response = self.client.get(self.products_list_url + '?sort=invalid_field')
        self.assertEqual(response.status_code, 200)


class TestProductDetailView(TestCase):
    """
    Test case for the product_detail view.
    """
    def setUp(self):
        """
        Set up test data.
        """
        # Create a test product
        self.product = Product.objects.create(
            name='Test Product',
            description='Test Description',
            price=19.99,
            stock=10,
        )
        self.product_id = self.product.pk
        self.client = Client()

    def test_product_detail_view(self):
        """
        Test product_detail view with a valid product_id.
        """
        # Issue a GET request to product_detail view
        response = self.client.get(reverse('product_detail', args=[self.product_id]))

        # Check that the response is successful
        self.assertEqual(response.status_code, 200)

        # Check that the correct product is rendered in the context
        self.assertIn('product', response.context)
        rendered_product = response.context['product']
        self.assertEqual(rendered_product, self.product)

        # Assert the correct template is used
        self.assertTemplateUsed(response, 'products/product_detail.html')


class TestAddProductView(TestCase):
    """
    Test case for the add_product view.
    """

    def setUp(self):
        """
        Set up test data.
        """
        # Create a superuser for testing
        self.user = User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='admin'
        )
        self.client = Client()
        self.client.force_login(self.user)

    def test_add_product_view_post_success(self):
        """
        Test POST request to add_product view with valid data.
        """
        # Prepare POST data
        post_data = {
            'name': 'Test Product',
            'description': 'Test Description',
            'price': 19.99,
            'stock': 10,
            # Remove 'image' field from POST data
        }

        # Issue a POST request to add_product view
        response = self.client.post(reverse('add_product'), post_data)

        # Check that the product was added to the database
        self.assertEqual(Product.objects.count(), 1)
        product = Product.objects.first()

        # Check that the response is a redirect (successful form submission)
        self.assertRedirects(response, reverse('product_detail', args=[product.id]))

        # Check success message in messages
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'Successfully added the product!')

    def test_add_product_view_post_fail_invalid_form(self):
        """
        Test POST request to add_product view with invalid data.
        """
        # Prepare POST data with invalid data
        post_data = {
            'name': '',
            'description': 'Test Description',
            'price': 19.99,
            'stock': 10,
            # Add any other required fields for your ProductForm
        }

        # Issue a POST request to add_product view with invalid data
        response = self.client.post(reverse('add_product'), post_data)

        # Check that the response is successful (validation error, same page reload)
        self.assertEqual(response.status_code, 200)

        # Check that the form is present in the context
        self.assertIn('form', response.context)
        form = response.context['form']
        self.assertIsInstance(form, ProductForm)

        # Check error message in messages
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'Failed to add product. Please ensure the form is valid.')

        # Check that no product was added to the database
        self.assertEqual(Product.objects.count(), 0)  # No product should be added

    def test_add_product_view_post_fail_not_superuser(self):
        """
        Test POST request to add_product view when user is not a superuser.
        """
        # Create a regular user
        regular_user = User.objects.create_user(
            username='test_user',
            email='user@test.com',
            password='test_password'
        )
        self.client.force_login(regular_user)

        # Prepare POST data
        post_data = {
            'name': 'Test Product',
            'description': 'Test Description',
            'price': 19.99,
            'stock': 10,
            # Add any other required fields for your ProductForm
        }

        # Issue a POST request to add_product view as regular user
        response = self.client.post(reverse('add_product'), post_data)

        # Check that the response is a redirect (not authorized)
        self.assertRedirects(response, reverse('home'))

        # Check error message in messages
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'You do not have permission to do that.')

        # Check that no product was added to the database
        self.assertEqual(Product.objects.count(), 0)


class TestEditProductView(TestCase):
    """
    Test case for the edit_product view.
    """

    def setUp(self):
        """
        Set up test data.
        """
        self.client = Client()

        # Create a superuser
        self.superuser = get_user_model().objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='admin'
        )
        self.client.force_login(self.superuser)

        # Create a regular user
        self.user = get_user_model().objects.create_user(
            username='user',
            email='user@example.com',
            password='userpass'
        )

        # Create a product for testing
        self.product = Product.objects.create(
            name='Test Product',
            description='Test Description',
            price=19.99,
            stock=10,
        )
        self.product_id = self.product.pk

    def test_edit_product_view_get_superuser(self):
        """
        Test GET request to edit product view for a superuser.
        """
        url = reverse('edit_product', args=[self.product_id])
        response = self.client.get(url)

        # Check that the response is successful
        self.assertEqual(response.status_code, 200)

        # Check that the correct template is used
        self.assertTemplateUsed(response, 'products/edit_product.html')

        # Check that the product is in the context
        self.assertIn('product', response.context)
        self.assertEqual(response.context['product'], self.product)

    def test_edit_product_view_get_normal_user(self):
        """
        Test GET request to edit product view for a normal user (should be denied).
        """
        # Create a regular user
        regular_user = User.objects.create_user(username='test_user', email='user@test.com', password='test_password')
        self.client.force_login(regular_user)

        url = reverse('edit_product', args=[self.product_id])
        response = self.client.get(url)

        # Check that the response is a redirect (normal user should be denied)
        self.assertRedirects(response, reverse('home'))

        # Check for an error message in messages
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'You do not have permission to do that.')

        # Ensure that the product is not editable by a normal user
        product = Product.objects.get(pk=self.product_id)
        self.assertEqual(product.name, 'Test Product')

    def test_edit_product_view_post_success(self):
        """
        Test POST request to edit product view with valid data.
        """
        url = reverse('edit_product', args=[self.product_id])
        post_data = {
            'name': 'Updated Product',
            'description': 'Updated Description',
            'price': 25.99,
            'stock': 15,
        }

        response = self.client.post(url, post_data)

        # Check that the response is a redirect (successful form submission)
        self.assertRedirects(response, reverse('product_detail', args=[self.product_id]))

        # Check success message in messages
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'Updated the product details!')

        # Refresh the product from the database and check updated fields
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Updated Product')
        self.assertEqual(self.product.description, 'Updated Description')
        self.assertEqual(float(self.product.price), 25.99)
        self.assertEqual(self.product.stock, 15)

    def test_edit_product_view_post_fail_invalid_form(self):
        """
        Test POST request to edit product view with invalid data.
        """
        url = reverse('edit_product', args=[self.product_id])
        post_data = {
            'name': '',  # Invalid: Name is required
            'description': 'Updated Description',
            'price': 25.99,
            'stock': 15,
        }

        response = self.client.post(url, post_data)

        # Check that the response is successful (validation error, same page reload)
        self.assertEqual(response.status_code, 200)

        # Check that the form is present in the context
        self.assertIn('form', response.context)
        form = response.context['form']
        self.assertIsInstance(form, ProductForm)

        # Check for at least one error message
        messages = list(get_messages(response.wsgi_request))
        self.assertGreater(len(messages), 0)

        # Refresh the product from the database and ensure no changes were made
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Test Product')
        self.assertEqual(self.product.description, 'Test Description')
        self.assertEqual(float(self.product.price), 19.99)
        self.assertEqual(self.product.stock, 10)

    def test_edit_product_view_get_unauthenticated(self):
        """
        Test GET request to edit product view when user is not authenticated.
        """
        self.client.logout()
        url = reverse('edit_product', args=[self.product_id])
        response = self.client.get(url)

        # Check that the response is a redirect (to login page)
        self.assertRedirects(response, f'/accounts/login/?next={url}')

        # Ensure the product details remain unchanged
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Test Product')
        self.assertEqual(self.product.description, 'Test Description')
        self.assertEqual(float(self.product.price), 19.99)
        self.assertEqual(self.product.stock, 10)


class TestDeleteProductView(TestCase):
    def setUp(self):
        self.client = Client()
        self.superuser = User.objects.create_superuser('admin', 'admin@example.com', 'adminpassword')
        self.client.force_login(self.superuser)
        self.product = Product.objects.create(
            name='Test Product',
            description='Test Description',
            price=19.99,
            stock=10,
        )

    def test_delete_product_superuser(self):
        """
        A superuser's POST (what the delete modal sends) soft-deletes the
        product: it stays in the database but is hidden from the shop.
        """
        url = reverse('delete_product', args=[self.product.id])
        response = self.client.post(url)

        self.assertRedirects(response, reverse('products'), fetch_redirect_response=False)
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active)
        self.assertFalse(Product.active.filter(pk=self.product.id).exists())

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'Product removed!')

    def test_delete_product_get_is_rejected(self):
        """
        GET can't delete (no CSRF protection on GET): a link or <img> on
        another site must not remove products.
        """
        url = reverse('delete_product', args=[self.product.id])
        response = self.client.get(url)

        self.assertEqual(response.status_code, 405)
        self.product.refresh_from_db()
        self.assertTrue(self.product.is_active)

    def test_delete_product_normal_user(self):
        """
        A normal user's POST is refused and the product stays on sale.
        """
        normal_user = User.objects.create_user('user', 'user@example.com', 'userpassword')
        self.client.force_login(normal_user)

        url = reverse('delete_product', args=[self.product.id])
        response = self.client.post(url)

        self.assertEqual(response.status_code, 302)  # Redirected to home page
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'You do not have permission to do that.')
        self.product.refresh_from_db()
        self.assertTrue(self.product.is_active)

    def test_delete_modal_posts_a_form(self):
        """ The confirmation modal submits a POST form with a CSRF token. """
        response = self.client.get(reverse('product_detail', args=[self.product.id]))
        delete_url = reverse('delete_product', args=[self.product.id])
        self.assertContains(response, f'action="{delete_url}" method="POST"')
        self.assertNotContains(response, f'href="{delete_url}"')


class TestInactiveProductsAreHidden(TestCase):
    """ A soft-deleted product disappears from every shopper-facing place. """

    def setUp(self):
        self.on_sale = Product.objects.create(
            name='On Sale', description='x', price=10, stock=5,
        )
        self.removed = Product.objects.create(
            name='Removed', description='x', price=10, stock=5, is_active=False,
        )

    def test_hidden_from_product_list(self):
        response = self.client.get(reverse('products'))
        names = [p.name for p in response.context['products']]
        self.assertEqual(names, ['On Sale'])

    def test_detail_page_404s(self):
        response = self.client.get(reverse('product_detail', args=[self.removed.id]))
        self.assertEqual(response.status_code, 404)

    def test_hidden_from_sitemap(self):
        body = self.client.get('/sitemap.xml').content.decode()
        self.assertIn(f'/products/{self.on_sale.id}/', body)
        self.assertNotIn(f'/products/{self.removed.id}/', body)

    def test_cannot_be_added_to_cart(self):
        response = self.client.post(
            reverse('add_to_cart', args=[self.removed.id]), {'quantity': 1}
        )
        self.assertEqual(response.status_code, 404)

    def test_dropped_from_existing_cart(self):
        session = self.client.session
        session['cart'] = {str(self.on_sale.id): 1, str(self.removed.id): 2}
        session.save()
        response = self.client.get(reverse('view_cart'))
        self.assertEqual(response.context['product_count'], 1)
        self.assertEqual(response.context['grand_total'], 10)


class TestProductOrdering(TestCase):
    """ Listings have a fixed order, so pagination is stable. """

    def test_default_order_is_by_name(self):
        for name in ['Charlie', 'alpha', 'Bravo']:
            Product.objects.create(name=name, description='x', price=5, stock=1)
        response = self.client.get(reverse('products'))
        self.assertTrue(response.context['products'].paginator.object_list.ordered)
        self.assertEqual(
            [p.name for p in response.context['products']],
            list(Product.objects.values_list('name', flat=True)),
        )

    def test_equal_prices_are_tie_broken_by_id(self):
        ids = [
            Product.objects.create(name=f'P{i}', description='x', price=5, stock=1).id
            for i in range(3)
        ]
        response = self.client.get(reverse('products') + '?sort=price&direction=asc')
        self.assertEqual([p.id for p in response.context['products']], ids)


class TestProductForm(TestCase):
    """ Test the ProductForm. """

    def setUp(self):
        self.category = Category.objects.create(
            name='Test Category',
            display_name='Test Category Display'
        )

    def test_valid_form(self):
        """ Test that a form with required fields is valid. """
        form = ProductForm({
            'name': 'Test Product',
            'description': 'Test description',
            'price': '9.99',
            'stock': 10,
        })
        self.assertTrue(form.is_valid())

    def test_name_required(self):
        """ Test that name is required. """
        form = ProductForm({
            'name': '',
            'description': 'Test description',
            'price': '9.99',
            'stock': 10,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_description_required(self):
        """ Test that description is required. """
        form = ProductForm({
            'name': 'Test Product',
            'description': '',
            'price': '9.99',
            'stock': 10,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('description', form.errors)

    def test_price_required(self):
        """ Test that price is required. """
        form = ProductForm({
            'name': 'Test Product',
            'description': 'Test description',
            'price': '',
            'stock': 10,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('price', form.errors)

    def test_category_optional(self):
        """ Test that category is optional. """
        form = ProductForm({
            'name': 'Test Product',
            'description': 'Test description',
            'price': '9.99',
            'stock': 10,
        })
        self.assertTrue(form.is_valid())

    def test_fields_are_not_pill_shaped(self):
        """
        No field carries 'rounded-5': under Bootstrap 5 that class makes
        pill-shaped inputs (it did nothing under Bootstrap 4).
        """
        form = ProductForm()
        for field in form.fields:
            self.assertNotIn(
                'rounded-5',
                form.fields[field].widget.attrs.get('class', '')
            )


class TestAddProductPage(TestCase):
    """ A superuser can open the empty Add Product form. """

    def test_get_shows_empty_form(self):
        admin = User.objects.create_superuser('admin', 'admin@example.com', 'pw')
        self.client.force_login(admin)
        response = self.client.get(reverse('add_product'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'products/add_product.html')
        self.assertIsInstance(response.context['form'], ProductForm)
        self.assertFalse(response.context['form'].is_bound)
