from django.test import TestCase
from django.urls import reverse


class TestHomeView(TestCase):

    def test_home_view(self):
        """
        Test the home view.
        """
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/index.html')


class TestAboutView(TestCase):

    def test_about_view(self):
        """
        Test the about view.
        """
        response = self.client.get(reverse('about'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/about.html')


class TestDeliveryView(TestCase):

    def test_delivery_view(self):
        """
        Test the delivery view.
        """
        response = self.client.get(reverse('delivery'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/delivery.html')


class TestTermsView(TestCase):

    def test_terms_view(self):
        """
        Test the terms & conditions view view.
        """
        response = self.client.get(reverse('terms'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/terms.html')


class TestCookiePolicyView(TestCase):

    def test_cookie_policy_view(self):
        """
        Test the cookie policy view.
        """
        response = self.client.get(reverse('cookie_policy'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/cookie_policy.html')


class TestPrivacyPolicyView(TestCase):

    def test_privacy_policy_view(self):
        """
        Test the privacy policy view.
        """
        response = self.client.get(reverse('privacy_policy'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/privacy_policy.html')


class TestErrorHandlers(TestCase):
    """ T3: the custom 404 and 500 pages return the right status codes. """

    def test_404_page_returns_404(self):
        response = self.client.get('/this-page-does-not-exist/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, 'errors/404.html')

    def test_500_page_returns_500(self):
        from django.contrib.auth.models import AnonymousUser
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory
        from sue_bensassi_designs.views import handler500

        request = RequestFactory().get('/')
        SessionMiddleware(lambda r: None).process_request(request)
        request.user = AnonymousUser()

        response = handler500(request)

        self.assertEqual(response.status_code, 500)
        self.assertIn(b'Internal Server Error', response.content)


class TestRateLimit(TestCase):
    """ core.ratelimit: real client IP behind Heroku's router. """

    def make_request(self, remote='10.1.2.3', forwarded=None):
        from django.test import RequestFactory
        extra = {'REMOTE_ADDR': remote}
        if forwarded:
            extra['HTTP_X_FORWARDED_FOR'] = forwarded
        return RequestFactory().post('/', **extra)

    def test_without_trusted_proxy_uses_remote_addr(self):
        from core.ratelimit import client_ip
        request = self.make_request(forwarded='198.51.100.7')
        with self.settings(ALLAUTH_TRUSTED_PROXY_COUNT=0):
            self.assertEqual(client_ip(request), '10.1.2.3')

    def test_behind_heroku_uses_last_forwarded_address(self):
        """ Earlier entries can be forged by the client; the last is Heroku's. """
        from core.ratelimit import client_ip
        request = self.make_request(forwarded='1.2.3.4, 198.51.100.7')
        with self.settings(ALLAUTH_TRUSTED_PROXY_COUNT=1):
            self.assertEqual(client_ip(request), '198.51.100.7')

    def test_limit_counts_attempts_per_visitor(self):
        from core.ratelimit import rate_limited
        request = self.make_request(remote='203.0.113.5')
        results = [rate_limited(request, 'test', 3, 60) for _ in range(5)]
        self.assertEqual(results, [False, False, False, True, True])
        other = self.make_request(remote='203.0.113.6')
        self.assertFalse(rate_limited(other, 'test', 3, 60))


class TestMobileHeader(TestCase):
    """
    Below 992px the desktop top row is hidden, so the mobile header must
    provide search, account and cart links.
    """

    def get_home(self):
        return self.client.get(reverse('home')).content.decode()

    def test_mobile_header_is_rendered(self):
        html = self.get_home()
        self.assertIn('id="mobile-search"', html)
        self.assertIn('id="user-options"', html)
        self.assertIn('placeholder="Search our site"', html)

    def test_anonymous_visitor_can_log_in_and_register_on_mobile(self):
        html = self.get_home()
        # Each link appears twice: desktop row + mobile header.
        self.assertEqual(html.count(f'href="{reverse("account_login")}"'), 2)
        self.assertEqual(html.count(f'href="{reverse("account_signup")}"'), 2)
        self.assertEqual(html.count(f'href="{reverse("view_cart")}"'), 2)

    def test_logged_in_user_gets_profile_and_modal_logout_on_mobile(self):
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user('member', 'm@example.com', 'pw')
        self.client.force_login(user)
        html = self.get_home()
        self.assertEqual(html.count(f'href="{reverse("profile")}"'), 2)
        # Both logout links open the POST confirmation modal.
        self.assertEqual(html.count('data-logout-link'), 2)

    def test_search_inputs_have_accessible_names(self):
        html = self.get_home()
        self.assertIn('aria-label="Search for a product"', html)
        self.assertIn('aria-label="Search our site"', html)


class TestRateLimitExpiryRace(TestCase):
    """ The counter expiring between add() and incr() starts a fresh count. """

    def test_counter_restarts_if_it_expired_mid_update(self):
        from unittest.mock import patch
        from django.core.cache import cache
        from django.test import RequestFactory
        from core.ratelimit import rate_limited
        request = RequestFactory().post('/', REMOTE_ADDR='203.0.113.50')
        with patch('core.ratelimit.cache.incr', side_effect=ValueError):
            self.assertFalse(rate_limited(request, 'race', 3, 60))
        self.assertEqual(cache.get('ratelimit:race:203.0.113.50'), 1)
