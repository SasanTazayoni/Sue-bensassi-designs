from django.test import TestCase, Client
from django.urls import reverse
from django.http import JsonResponse
from django.core import mail
from django.conf import settings
from django.template.loader import render_to_string
from django.core.mail import send_mail
from newsletter.models import NewsletterSubscription


class TestNewsletterSubscriptionModel(TestCase):
    """ Test the NewsletterSubscription model. """

    def test_str(self):
        """ Test the string representation returns the email. """
        sub = NewsletterSubscription.objects.create(email='model@example.com')
        self.assertEqual(str(sub), 'model@example.com')


class TestNewsletterSubscribeView(TestCase):
    """
    Test case for the newsletter subscribe view.
    """
    def setUp(self):
        """
        Set up the test environment.
        """
        self.client = Client()

    def test_valid_form_submission(self):
        """
        Test valid form submission in the newsletter_subscribe view.
        """
        form_data = {
            'email': 'test@example.com',
        }
        response = self.client.post(reverse('newsletter_subscribe'), form_data)

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            str(response.content, encoding='utf8'),
            {"success": True, "message": "Thank you for subscribing!"}
        )

        self.assertEqual(NewsletterSubscription.objects.count(), 1)
        subscription = NewsletterSubscription.objects.first()
        self.assertEqual(subscription.email, 'test@example.com')

    def test_invalid_form_submission(self):
        """
        Test invalid form submission in the newsletter_subscribe view.
        """
        form_data = {}
        response = self.client.post(reverse('newsletter_subscribe'), form_data)

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            str(response.content, encoding='utf8'),
            {"success": False, "message": "A valid Email is required."}
        )

        self.assertEqual(NewsletterSubscription.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_blank_form_submission(self):
        """
        Test blank form submission in the newsletter_subscribe view.
        """
        form_data = {'email': ''}
        response = self.client.post(reverse('newsletter_subscribe'), form_data)

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            str(response.content, encoding='utf8'),
            {"success": False, "message": "A valid Email is required."}
        )

        self.assertEqual(NewsletterSubscription.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_duplicate_email_submission(self):
        """
        Test submitting a duplicate email in the newsletter_subscribe view.
        """
        # Create a subscription with the email first
        NewsletterSubscription.objects.create(email='test@example.com')

        # Attempt to subscribe again with the same email
        form_data = {'email': 'test@example.com'}
        response = self.client.post(reverse('newsletter_subscribe'), form_data)

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            str(response.content, encoding='utf8'),
            {"success": False, "message": "This email is already subscribed."}
        )


class TestNewsletterValidationAndLimits(TestCase):
    """ Server-side validation and rate limiting (SEC8). """

    def subscribe(self, email, ip='203.0.113.1'):
        return self.client.post(
            reverse('newsletter_subscribe'), {'email': email}, REMOTE_ADDR=ip
        )

    def test_invalid_email_rejected_on_the_server(self):
        """ The JS check can be bypassed, so the server validates too. """
        for bad in ['not-an-email', 'a@b', 'x' * 300 + '@example.com', '  ']:
            with self.subTest(email=bad):
                response = self.subscribe(bad)
                self.assertFalse(response.json()['success'])
        self.assertEqual(NewsletterSubscription.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_duplicate_check_ignores_case_and_spaces(self):
        self.subscribe('reader@example.com')
        response = self.subscribe('  Reader@Example.COM ')
        self.assertEqual(response.json()['message'], 'This email is already subscribed.')
        self.assertEqual(NewsletterSubscription.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_rate_limit_after_five_attempts(self):
        for i in range(5):
            self.assertEqual(self.subscribe(f'person{i}@example.com').status_code, 200)
        response = self.subscribe('person6@example.com')

        self.assertEqual(response.status_code, 429)
        self.assertFalse(response.json()['success'])
        self.assertEqual(NewsletterSubscription.objects.count(), 5)
        self.assertEqual(len(mail.outbox), 5)

    def test_rate_limit_is_per_visitor(self):
        for i in range(5):
            self.subscribe(f'person{i}@example.com', ip='203.0.113.1')
        response = self.subscribe('other@example.com', ip='203.0.113.2')
        self.assertEqual(response.status_code, 200)

    def test_welcome_email_failure_still_subscribes(self):
        """ The subscription is kept and the visitor sees success. """
        from unittest.mock import patch
        import smtplib
        with patch('newsletter.views.send_mail',
                   side_effect=smtplib.SMTPException('mail down')), \
                self.assertLogs('newsletter.views', level='ERROR'):
            response = self.subscribe('reader@example.com')
        self.assertTrue(response.json()['success'])
        self.assertTrue(NewsletterSubscription.objects.filter(
            email='reader@example.com').exists())


class TestNewsletterSimultaneousSignup(TestCase):
    """ Two sign-ups for the same address at the same instant. """

    def test_duplicate_created_by_a_parallel_request(self):
        from unittest.mock import patch
        from django.db import IntegrityError
        with patch('newsletter.views.NewsletterSubscription.objects.create',
                   side_effect=IntegrityError):
            response = self.client.post(
                reverse('newsletter_subscribe'), {'email': 'race@example.com'})
        self.assertEqual(response.json(), {
            'success': False, 'message': 'This email is already subscribed.'})
        self.assertEqual(len(mail.outbox), 0)
