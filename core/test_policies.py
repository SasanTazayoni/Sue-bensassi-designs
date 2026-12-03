"""
Footer pages match how the site works, and expired rate-limit data
(which holds IP addresses) is really deleted.
"""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import DatabaseError, connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import middleware
from core.middleware import delete_expired_cache_entries


def cache_keys():
    with connection.cursor() as cursor:
        cursor.execute('SELECT cache_key FROM django_cache')
        return {row[0] for row in cursor.fetchall()}


class ExpiredCacheCleanupTests(TestCase):

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_deletes_expired_entries_and_keeps_live_ones(self):
        cache.set('ratelimit:contact:203.0.113.9', 1, timeout=60 * 60)
        cache.set('ratelimit:contact:198.51.100.7', 1, timeout=60 * 60)
        later = timezone.now() + timedelta(hours=1, minutes=1)
        cache.set('still-live', 1, timeout=3 * 60 * 60)

        with patch('core.middleware.timezone.now', return_value=later):
            deleted = delete_expired_cache_entries()

        self.assertEqual(deleted, 2)
        remaining = cache_keys()
        self.assertEqual(len(remaining), 1)
        self.assertTrue(next(iter(remaining)).endswith('still-live'))

    @override_settings(CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_other_cache_backends_are_left_alone(self):
        self.assertEqual(delete_expired_cache_entries(), 0)

    def test_middleware_cleans_up_at_most_every_ten_minutes(self):
        with patch.object(middleware, '_last_cleanup', None), \
                patch('core.middleware.delete_expired_cache_entries') as clean, \
                patch('core.middleware.time.monotonic') as clock:
            clock.return_value = 1000.0
            self.client.get(reverse('about'))
            clock.return_value = 1000.0 + 9 * 60
            self.client.get(reverse('about'))
            self.assertEqual(clean.call_count, 1)

            clock.return_value = 1000.0 + 10 * 60
            self.client.get(reverse('about'))
            self.assertEqual(clean.call_count, 2)

    def test_cleanup_failure_does_not_break_the_page(self):
        with patch.object(middleware, '_last_cleanup', None), \
                patch('core.middleware.delete_expired_cache_entries',
                      side_effect=DatabaseError('boom')), \
                self.assertLogs('core.middleware', level='ERROR'):
            response = self.client.get(reverse('about'))
        self.assertEqual(response.status_code, 200)


class PolicyPageTests(TestCase):

    @override_settings(CONTACT_ADDRESS=['Test Shop', '1 High Street', 'AB1 2CD'])
    def test_address_comes_from_settings(self):
        privacy = self.client.get(reverse('privacy_policy'))
        self.assertContains(privacy, 'Test Shop, 1 High Street, AB1 2CD')
        self.assertContains(privacy, 'data controller')
        terms = self.client.get(reverse('terms'))
        self.assertContains(terms, 'Test Shop<br>1 High Street<br>AB1 2CD')

    def test_privacy_policy_says_ip_addresses_are_deleted(self):
        response = self.client.get(reverse('privacy_policy'))
        self.assertContains(response, 'It is then deleted automatically.')
        self.assertNotContains(response, 'up to one hour')

    def test_delivery_page_points_to_contact_for_extras(self):
        """ Checkout only offers free standard delivery, so next day and
        made-to-order delivery are arranged by contacting the shop. """
        response = self.client.get(reverse('delivery'))
        self.assertContains(response, 'by arrangement')
        self.assertNotContains(response, 'check the product page')
        self.assertContains(response, 'contact us</a> before ordering')
        self.assertContains(response, 'contact us</a> for details before ordering')
        self.assertNotContains(response, 'Next day delivery available')

    def test_about_page_typo_fixed(self):
        response = self.client.get(reverse('about'))
        self.assertContains(response, 'can be made to order')

    def test_login_asks_for_email(self):
        response = self.client.get(reverse('account_login'))
        self.assertContains(response, 'placeholder="Enter your email"')
        self.assertNotContains(response, 'username')
