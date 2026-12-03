"""
Page titles, descriptions, share previews and heading structure (batch G).
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from contact.models import Enquiry

SITE = 'Sue Bensassi Designs'

PUBLIC_PAGES = [
    'home', 'about', 'contact', 'delivery', 'terms', 'privacy_policy',
    'cookie_policy', 'products', 'account_login', 'account_signup',
    'account_reset_password',
]


def _title(html):
    return re.search(r'<title>(.*?)</title>', html, re.S).group(1).strip()


def _meta(html, attr, name):
    match = re.search(
        rf'<meta {attr}="{re.escape(name)}" content="(.*?)">', html, re.S)
    return match.group(1) if match else None


class TestPageTitles(TestCase):
    """ SEO1: every title names the page and the site, never "- Login". """

    def test_public_pages_have_full_titles(self):
        for name in PUBLIC_PAGES:
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                title = _title(html)
                self.assertFalse(title.startswith('-'), title)
                self.assertIn(SITE, title)

    def test_404_title(self):
        html = self.client.get('/no-such-page/').content.decode()
        self.assertEqual(_title(html), f'Page Not Found | {SITE}')

    def test_edit_enquiry_title_and_heading(self):
        """ SEO5: the edit enquiry page now has a title and an <h1>. """
        user = User.objects.create_user('enq', 'e@example.com', 'pw')
        enquiry = Enquiry.objects.create(
            name='Enq', email='e@example.com', message='Hi',
            user_profile=user.userprofile)
        self.client.force_login(user)

        html = self.client.get(
            reverse('edit_enquiry', args=[enquiry.pk])).content.decode()

        self.assertEqual(_title(html), f'Edit Enquiry | {SITE}')
        self.assertEqual(html.count('<h1'), 1)


class TestDescriptions(TestCase):
    """ SEO2: descriptions fit in a search result (at most 160 characters). """

    def test_descriptions_are_not_cut_off(self):
        for name in PUBLIC_PAGES:
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                description = _meta(html, 'name', 'description')
                self.assertTrue(description)
                self.assertLessEqual(len(description), 160, description)

    def test_main_pages_have_their_own_description(self):
        for name in ['home', 'about', 'products']:
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                self.assertGreaterEqual(
                    len(_meta(html, 'name', 'description')), 120)


class TestSharePreviews(TestCase):
    """ SEO4: policy pages have their own share preview; images use static. """

    def test_policy_pages_have_their_own_share_text(self):
        default = _meta(self.client.get(reverse('home')).content.decode(),
                        'property', 'og:title')
        for name in ['terms', 'privacy_policy', 'cookie_policy']:
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                self.assertNotEqual(_meta(html, 'property', 'og:title'),
                                    default)
                self.assertEqual(_meta(html, 'property', 'og:description'),
                                 _meta(html, 'name', 'description'))

    def test_share_image_is_an_absolute_static_url(self):
        html = self.client.get(reverse('about')).content.decode()
        image = _meta(html, 'property', 'og:image')
        self.assertTrue(image.startswith('http://testserver/'), image)
        self.assertIn(settings.STATIC_URL + 'images/background', image)


class TestCheckoutStructure(TestCase):
    """ SEO5 + A7: one <h1>, and the payment overlay is announced. """

    def test_checkout_overlay_is_a_status_not_a_heading(self):
        template = (Path(settings.BASE_DIR) / 'checkout' / 'templates' /
                    'checkout' / 'checkout.html').read_text(encoding='utf-8')
        self.assertEqual(template.count('<h1'), 1)
        self.assertIn('class="loading-spinner" role="status"', template)
        self.assertIn('Processing your payment', template)


class TestPerformanceHints(TestCase):
    """ PERF3 + SEO7: fonts load via <link>; main images load first. """

    def test_fonts_load_with_link_not_import(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' /
               'styles.css').read_text(encoding='utf-8')
        self.assertNotIn('@import', css)
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('<link rel="preconnect" href="https://fonts.gstatic.com"'
                      ' crossorigin>', html)
        self.assertIn('href="https://fonts.googleapis.com/css2?family=Montserrat',
                      html)

    def test_home_preloads_hero_image(self):
        html = self.client.get(reverse('home')).content.decode()
        self.assertRegex(html, r'<link rel="preload" as="image" '
                               r'href="[^"]*hero-image[^"]*\.png"')

    def test_other_pages_do_not_preload_it(self):
        html = self.client.get(reverse('about')).content.decode()
        self.assertNotIn('rel="preload"', html)


class TestWebManifest(TestCase):
    """ SEO6: the manifest has the required start_url. """

    def test_manifest_has_start_url(self):
        path = (Path(settings.BASE_DIR) / 'static' / 'favicon' /
                'site.webmanifest')
        manifest = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(manifest['start_url'], '/')


class TestTemplateComments(TestCase):
    """ {# #} comments only work on one line; a two-line one is shown on the
    page as text. Use {% comment %} for longer notes. """

    def test_no_multiline_hash_comments(self):
        base = Path(settings.BASE_DIR)
        skip = {'.venv', 'htmlcov', 'staticfiles', 'node_modules'}
        broken = []
        for path in base.rglob('*.html'):
            if skip & set(path.relative_to(base).parts):
                continue
            for number, line in enumerate(
                    path.read_text(encoding='utf-8').splitlines(), 1):
                if '{#' in line and '#}' not in line:
                    broken.append(f'{path.relative_to(base)}:{number}')
        self.assertEqual(broken, [])
