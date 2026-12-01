"""
End-to-end tests for the account pages and flows provided by django-allauth
and the project's overridden templates in templates/account/.

These guard Django/allauth upgrades: they check that every overridden page
still renders, and that signup, email confirmation, login by email and
password reset still work end to end.
"""
import re

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

PASSWORD = 'Str0ng-Test-Pass!'


def make_user(username='shopper', email='shopper@example.com',
              verified=True):
    user = User.objects.create_user(username, email, PASSWORD)
    EmailAddress.objects.create(
        user=user, email=email, verified=verified, primary=True
    )
    return user


def first_url_in(text):
    return re.search(r'https?://\S+', text).group(0)


class AccountPagesRenderTest(TestCase):
    """ Every overridden account page renders with its template. """

    def test_anonymous_pages(self):
        pages = {
            'account_login': 'account/login.html',
            'account_signup': 'account/signup.html',
            'account_reset_password': 'account/password_reset.html',
            'account_reset_password_done': 'account/password_reset_done.html',
            'account_email_verification_sent': 'account/verification_sent.html',
        }
        for name, template in pages.items():
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template)

    def test_logged_in_pages(self):
        self.client.force_login(make_user())
        pages = {
            'account_logout': 'account/logout.html',
            'account_email': 'account/email.html',
            'account_change_password': 'account/password_change.html',
        }
        for name, template in pages.items():
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template)

    def test_email_page_lists_address(self):
        self.client.force_login(make_user())
        response = self.client.get(reverse('account_email'))
        self.assertContains(response, 'shopper@example.com')

    def test_admin_loads_for_superuser(self):
        admin = User.objects.create_superuser('admin', 'a@example.com', PASSWORD)
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/').status_code, 200)


class SignupFlowTest(TestCase):
    """ Signup -> confirmation email -> confirm -> log in by email. """

    def test_signup_confirm_and_login(self):
        response = self.client.post(reverse('account_signup'), {
            'username': 'newshopper',
            'email': 'new@example.com',
            'email2': 'new@example.com',
            'password1': PASSWORD,
            'password2': PASSWORD,
        })
        self.assertRedirects(
            response, reverse('account_email_verification_sent'),
            fetch_redirect_response=False,
        )
        user = User.objects.get(username='newshopper')
        self.assertFalse(
            EmailAddress.objects.get(user=user).verified
        )

        # The confirmation email contains a working link.
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        confirm_url = first_url_in(mail.outbox[0].body)
        confirm_path = re.sub(r'^https?://[^/]+', '', confirm_url)

        response = self.client.get(confirm_path)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'account/email_confirm.html')
        self.assertContains(response, 'new@example.com')

        self.client.post(confirm_path)
        self.assertTrue(EmailAddress.objects.get(user=user).verified)

        # Log in with the email address (ACCOUNT login method = email).
        self.client.logout()
        response = self.client.post(reverse('account_login'), {
            'login': 'new@example.com',
            'password': PASSWORD,
        })
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.assertEqual(
            int(self.client.session['_auth_user_id']), user.pk
        )

    def test_signup_rejects_mismatched_emails(self):
        response = self.client.post(reverse('account_signup'), {
            'username': 'newshopper',
            'email': 'new@example.com',
            'email2': 'other@example.com',
            'password1': PASSWORD,
            'password2': PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='newshopper').exists())
        self.assertTrue(response.context['form'].errors)

    def test_signup_requires_username(self):
        response = self.client.post(reverse('account_signup'), {
            'email': 'new@example.com',
            'email2': 'new@example.com',
            'password1': PASSWORD,
            'password2': PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('username', response.context['form'].errors)


class LoginTest(TestCase):

    def test_login_with_email(self):
        user = make_user()
        response = self.client.post(reverse('account_login'), {
            'login': 'shopper@example.com',
            'password': PASSWORD,
        })
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_unverified_email_cannot_log_in(self):
        make_user(verified=False)
        response = self.client.post(reverse('account_login'), {
            'login': 'shopper@example.com',
            'password': PASSWORD,
        })
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(response.status_code, 302)

    def test_wrong_password_shows_error(self):
        make_user()
        response = self.client.post(reverse('account_login'), {
            'login': 'shopper@example.com',
            'password': 'wrong-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid username or password')


class PasswordResetFlowTest(TestCase):
    """ Request reset -> email link -> set new password -> log in. """

    def test_full_reset(self):
        make_user()
        response = self.client.post(reverse('account_reset_password'), {
            'email': 'shopper@example.com',
        })
        self.assertRedirects(
            response, reverse('account_reset_password_done'),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 1)
        reset_path = re.sub(
            r'^https?://[^/]+', '', first_url_in(mail.outbox[0].body)
        )

        # allauth swaps the key for a session token and redirects.
        response = self.client.get(reset_path, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'account/password_reset_from_key.html')
        form_path = response.redirect_chain[-1][0] if response.redirect_chain \
            else reset_path

        new_password = 'An0ther-Str0ng-Pass!'
        response = self.client.post(form_path, {
            'password1': new_password,
            'password2': new_password,
        })
        self.assertRedirects(
            response, reverse('account_reset_password_from_key_done'),
            fetch_redirect_response=False,
        )

        response = self.client.post(reverse('account_login'), {
            'login': 'shopper@example.com',
            'password': new_password,
        })
        self.assertRedirects(response, '/', fetch_redirect_response=False)
