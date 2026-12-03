"""
Categories, product page links and shared templates (batch I: COR9,
COR11, DUP4, DUP5, DB5).
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib.admin.sites import site
from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import RequestFactory, TestCase
from django.urls import reverse

from products.models import Category, Product

BASE = Path(settings.BASE_DIR)


def fixture_category_names():
    data = json.loads((BASE / 'products' / 'fixtures' / 'products.json')
                      .read_text(encoding='utf-8'))
    return {row['fields']['name'] for row in data
            if row['model'] == 'products.category'}


class CategorySlugTests(TestCase):
    """ DB5: category names are unique slugs. """

    def test_names_must_be_unique(self):
        Category.objects.create(name='photo_frames', display_name='A')
        with self.assertRaises(IntegrityError):
            Category.objects.create(name='photo_frames', display_name='B')

    def test_name_is_read_only_in_admin_once_created(self):
        admin = site._registry[Category]
        request = RequestFactory().get('/')
        category = Category.objects.create(name='key_holders')
        self.assertEqual(admin.get_readonly_fields(request, category),
                         ('name',))
        self.assertEqual(admin.get_readonly_fields(request), ())


class CategoryLinkTests(TestCase):
    """ DUP5: every ?category= link in the templates points at a real
    category, so a typo (or a removed category) fails a test. """

    def test_template_links_use_known_categories(self):
        known = fixture_category_names()
        used = set()
        for path in BASE.rglob('*.html'):
            if {'.venv', 'htmlcov', 'staticfiles'} & set(path.parts):
                continue
            text = path.read_text(encoding='utf-8')
            for value in re.findall(r'\?category=([a-z0-9_,]+)', text):
                used.update(value.split(','))
        used.update(Category.NOTICE_BOARDS)
        self.assertTrue(used)
        self.assertEqual(used - known, set())

    def test_notice_boards_link_lists_every_notice_board(self):
        html = self.client.get(reverse('home')).content.decode()
        expected = '?category=' + ','.join(Category.NOTICE_BOARDS)
        self.assertIn(expected, html)

    def test_notice_board_buttons_only_for_notice_boards(self):
        Category.objects.create(name='linen_notice_boards',
                                display_name='Linen')
        Category.objects.create(name='photo_frames',
                                display_name='Photo Frames')
        html = self.client.get(
            reverse('products'),
            {'category': 'linen_notice_boards,photo_frames'}).content.decode()
        self.assertIn('<span>Linen</span>', html)
        self.assertNotIn('<span>Photo Frames</span>', html)


class PaginationLinkTests(TestCase):
    """ COR9: page links keep the search, URL-encoded. """

    def setUp(self):
        for number in range(13):
            Product.objects.create(name=f'Pens & pencils {number}',
                                   description='x', price=1, stock=1)

    def test_page_links_encode_the_search(self):
        response = self.client.get(reverse('products'),
                                   {'q': 'pens & pencils', 'sort': 'name'})
        html = response.content.decode()
        self.assertIn('href="?q=pens+%26+pencils&amp;sort=name&amp;page=2"',
                      html)

    def test_page_two_shows_the_rest_of_the_search(self):
        response = self.client.get(reverse('products'),
                                   {'q': 'pens & pencils', 'page': 2})
        self.assertEqual(len(response.context['products']), 1)

    def test_add_to_cart_form_has_no_stray_query_string(self):
        html = self.client.get(reverse('products')).content.decode()
        self.assertNotIn('/cart/add/' + str(Product.objects.first().pk) +
                         '/?', html)


class DeleteModalTests(TestCase):
    """ DUP4: one shared delete pop-up, only for superusers. """

    def setUp(self):
        self.product = Product.objects.create(name='Board', description='x',
                                              price=1, stock=1)
        self.boss = User.objects.create_superuser('boss', 'b@example.com',
                                                  'pw')

    def test_superuser_sees_delete_popup_on_both_pages(self):
        self.client.force_login(self.boss)
        for url in [reverse('products'),
                    reverse('product_detail', args=[self.product.pk])]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertTemplateUsed(
                    response, 'products/includes/delete_product_modal.html')
                self.assertContains(
                    response, reverse('delete_product', args=[self.product.pk]))

    def test_shoppers_do_not_get_the_popup(self):
        response = self.client.get(reverse('products'))
        self.assertNotContains(response, f'deleteModal{self.product.pk}')


class ProductFormPageTests(TestCase):
    """ DUP4: add and edit share one page and the image-name script. """

    def setUp(self):
        self.client.force_login(
            User.objects.create_superuser('boss', 'b@example.com', 'pw'))

    def test_add_and_edit_pages(self):
        product = Product.objects.create(name='Board', description='x',
                                         price=1, stock=1)
        cases = [
            (reverse('add_product'), 'Add a Product', '<span>Add</span>'),
            (reverse('edit_product', args=[product.pk]), 'Edit a Product',
             '<span>Update</span>'),
        ]
        for url, heading, button in cases:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertTemplateUsed(response, 'products/product_form.html')
                self.assertContains(response, f'<h1>{heading}</h1>')
                self.assertContains(response, f'action="{url}"')
                self.assertContains(response, button)
                self.assertContains(response, 'js/productImage.js')
                self.assertContains(response, 'id="id_image"')
                self.assertContains(response, 'id="filename"')


class ContactPhoneTests(TestCase):
    """ DUP5: the phone number comes from one setting. """

    def test_phone_number_comes_from_settings(self):
        with self.settings(CONTACT_PHONE='01234 567890'):
            for url in [reverse('contact'), reverse('privacy_policy')]:
                with self.subTest(url=url):
                    self.assertContains(self.client.get(url), '01234 567890')
