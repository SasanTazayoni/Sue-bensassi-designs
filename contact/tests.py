from django.test import TestCase, Client, RequestFactory
from django.http import Http404
from django.urls import reverse
from django.core import mail
from django.contrib.messages import get_messages
from contact.forms import ContactForm
from django.utils import timezone
from django.contrib.auth import get_user_model
from contact.models import Enquiry
from profiles.models import UserProfile


class TestEnquiryModel(TestCase):
    """ Test the Enquiry model. """

    def test_str(self):
        """ Test the string representation of an enquiry. """
        enquiry = Enquiry.objects.create(
            name='Test User',
            email='test@example.com',
            message='Hello',
        )
        self.assertIn('Test User', str(enquiry))
        self.assertIn('test@example.com', str(enquiry))

    def test_enquiry_kept_when_user_deleted(self):
        """ Deleting a user keeps their enquiries (like orders), unlinked. """
        user = get_user_model().objects.create_user('leaver', 'l@example.com', 'pw')
        enquiry = Enquiry.objects.create(
            name='Leaver', email='l@example.com', message='Hello',
            user_profile=user.userprofile,
        )
        user.delete()
        enquiry.refresh_from_db()
        self.assertIsNone(enquiry.user_profile)


class TestContactForm(TestCase):
    """ Test the ContactForm. """

    def test_valid_form(self):
        """ Test that a fully populated form is valid. """
        form = ContactForm({
            'name': 'Test User',
            'email': 'test@example.com',
            'message': 'This is a test message.',
        })
        self.assertTrue(form.is_valid())

    def test_invalid_email_format(self):
        """ Test that an invalid email format is rejected. """
        form = ContactForm({
            'name': 'Test User',
            'email': 'not-a-valid-email',
            'message': 'Test message',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_message_max_length(self):
        """ Test that message exceeding 1000 characters is rejected. """
        form = ContactForm({
            'name': 'Test User',
            'email': 'test@example.com',
            'message': 'x' * 1001,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('message', form.errors)

    def test_required_fields(self):
        form = ContactForm({})
        self.assertFalse(form.is_valid())
        for field in ['name', 'email', 'message']:
            with self.subTest(field=field):
                self.assertEqual(form.errors[field], ['This field is required.'])


class TestContactView(TestCase):
    """
    Test case for the contact view.
    """
    def setUp(self):
        """
        Set up the test environment.
        """
        self.client = Client()

    def test_valid_form_submission(self):
        """
        Test valid form submission in the contact view.
        """
        form_data = {
            'name': 'Test User',
            'email': 'test@example.com',
            'message': 'Test enquiry message.'  # Update the field name to 'message'
        }
        response = self.client.post(reverse('contact'), form_data)

        self.assertRedirects(response, reverse('contact_success'))

        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'Your enquiry has been sent successfully.')

        self.assertEqual(Enquiry.objects.count(), 1)
        enquiry = Enquiry.objects.first()
        self.assertEqual(enquiry.name, 'Test User')
        self.assertEqual(enquiry.email, 'test@example.com')
        self.assertEqual(enquiry.message, 'Test enquiry message.')

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'New Enquiry from Test User')
        self.assertIn('Test enquiry message.', mail.outbox[0].body)

    def test_blank_form_submission(self):
        """
        Test blank form submission in the contact view.
        """
        form_data = {}
        response = self.client.post(reverse('contact'), form_data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The form data you entered was invalid.')

        self.assertEqual(Enquiry.objects.count(), 0)

        self.assertEqual(len(mail.outbox), 0)


    def test_authenticated_user_email_prepopulated_and_readonly(self):
        """ Test GET contact page prepopulates and locks email for authenticated user. """
        user = get_user_model().objects.create_user(
            username='emailuser', password='testpass', email='prefill@example.com'
        )
        self.client.login(username='emailuser', password='testpass')
        response = self.client.get(reverse('contact'))
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertEqual(form.initial.get('email'), 'prefill@example.com')
        self.assertTrue(form.fields['email'].widget.attrs.get('readonly'))

    def test_valid_form_submission_authenticated_user(self):
        """
        Test valid form submission by an authenticated user links enquiry to profile.
        """
        user = get_user_model().objects.create_user(
            username='authuser', password='testpass'
        )
        self.client.login(username='authuser', password='testpass')

        form_data = {
            'name': 'Auth User',
            'email': 'auth@example.com',
            'message': 'Authenticated enquiry.'
        }
        response = self.client.post(reverse('contact'), form_data)
        self.assertRedirects(response, reverse('contact_success'))

        enquiry = Enquiry.objects.first()
        self.assertIsNotNone(enquiry.user_profile)
        self.assertEqual(enquiry.user_profile.user, user)

    def test_enquiry_from_user_without_profile_is_linked(self):
        """ Older accounts with no profile still see their enquiries. """
        user = get_user_model().objects.create_user(
            username='olduser', password='testpass')
        UserProfile.objects.filter(user=user).delete()
        self.client.login(username='olduser', password='testpass')

        self.client.post(reverse('contact'), {
            'name': 'Old User', 'email': 'old@example.com',
            'message': 'Hello.'})

        self.assertEqual(Enquiry.objects.get().user_profile,
                         UserProfile.objects.get(user=user))

    def test_invalid_form_submission(self):
        """ An invalid email (other fields filled in) is rejected. """
        response = self.client.post(reverse('contact'), {
            'name': 'Test User',
            'email': 'not-an-email',
            'message': 'Test enquiry message.',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The form data you entered was invalid.')
        self.assertIn('email', response.context['form'].errors)
        self.assertEqual(Enquiry.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_message_label_points_at_the_textarea(self):
        """ The Message label is connected to the textarea (A3). """
        response = self.client.get(reverse('contact'))
        self.assertContains(response, '<label for="id_message">')
        self.assertContains(response, 'id="id_message"')

    def test_error_toast_interrupts_but_success_toast_is_polite(self):
        """ Only errors use role="alert" (A6). """
        error = self.client.post(reverse('contact'), {})
        self.assertContains(error, 'role="alert" aria-live="assertive"')
        success = self.client.post(reverse('contact'), {
            'name': 'Test User', 'email': 'test@example.com', 'message': 'Hello.',
        }, follow=True)
        self.assertContains(success, 'role="status" aria-live="polite"')
        self.assertNotContains(success, 'role="alert"')


class TestContactSuccessView(TestCase):
    """
    Test case for the contact success view.
    """
    def test_contact_success_view(self):
        """
        Test the contact success view.
        """
        response = self.client.get(reverse('contact_success'))

        self.assertEqual(response.status_code, 200)

        self.assertTemplateUsed(response, 'contact/contact_success.html')


class EditEnquiryViewTests(TestCase):
    """ Test cases for the edit enquiry view. """

    def setUp(self):
        """ Set up test data before each test method execution. """
        self.user = get_user_model().objects.create_user(username='testuser', password='testpassword')
        self.user_profile = UserProfile.objects.get(user=self.user)
        self.client.login(username='testuser', password='testpassword')

        self.enquiry = Enquiry.objects.create(
            name='Test Enquiry',
            email='test@example.com',
            message='This is a test enquiry.',
            date_sent=timezone.now(),
            replied_to=False,
            user_profile=self.user_profile,
        )

    def test_get_edit_enquiry(self):
        """ Test GET request to edit an existing enquiry. """
        # Issue a GET request to edit an existing enquiry
        response = self.client.get(reverse('edit_enquiry', args=[self.enquiry.id]))

        # Check if the response status code is 200 (OK)
        self.assertEqual(response.status_code, 200)

        # Check if the form is rendered with correct initial data
        form = response.context['form']
        self.assertIsInstance(form, ContactForm)
        self.assertEqual(form.initial['name'], self.enquiry.name)
        self.assertEqual(form.initial['email'], self.enquiry.email)
        self.assertEqual(form.initial['message'], self.enquiry.message)

    def test_post_edit_enquiry(self):
        """ Test POST request to update an existing enquiry. """
        # Prepare POST data with updated information
        updated_data = {
            'name': 'Updated Name',
            'email': 'updated@example.com',
            'message': 'This is an updated message.',
        }

        # Issue a POST request to update the enquiry
        response = self.client.post(reverse('edit_enquiry', args=[self.enquiry.id]), updated_data)

        # Check if the form submission redirects to the 'profile' page
        self.assertRedirects(response, reverse('profile'))

        # Refresh the enquiry object from the database
        self.enquiry.refresh_from_db()

        # Name and message are updated; the email can't be changed (it is
        # locked in the form, and a posted value is ignored).
        self.assertEqual(self.enquiry.name, updated_data['name'])
        self.assertEqual(self.enquiry.email, 'test@example.com')
        self.assertEqual(self.enquiry.message, updated_data['message'])

    def test_invalid_post_edit_enquiry(self):
        """ Test POST request with invalid data to edit an existing enquiry. """
        # Prepare POST data with invalid information (missing required field)
        invalid_data = {
            'name': 'Updated Name',
            'email': 'test@example.com',
            'message': '',  # required
        }

        # Issue a POST request with invalid data
        response = self.client.post(reverse('edit_enquiry', args=[self.enquiry.id]), invalid_data)

        # The form renders back with the error and an error message
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'], 'message', 'This field is required.'
        )
        self.assertContains(response, 'The form data you entered was invalid.')

        # Refresh the enquiry object from the database and ensure it's not changed
        self.enquiry.refresh_from_db()
        self.assertNotEqual(self.enquiry.name, invalid_data['name'])
        self.assertEqual(self.enquiry.message, 'This is a test enquiry.')


    def test_get_edit_enquiry_email_readonly(self):
        """ Test GET edit enquiry page has email field set to readonly. """
        response = self.client.get(reverse('edit_enquiry', args=[self.enquiry.id]))
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertTrue(form.fields['email'].widget.attrs.get('readonly'))

    def test_unauthenticated_user_redirects(self):
        """ Test that an unauthenticated request is redirected to login. """
        self.client.logout()
        url = reverse('edit_enquiry', args=[self.enquiry.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('account_login'), response['Location'])

    def test_different_user_gets_404(self):
        """ Test that a different logged-in user cannot edit another user's enquiry. """
        from contact.views import edit_enquiry
        other_user = get_user_model().objects.create_user(username='otheruser', password='otherpassword')
        request = RequestFactory().get(reverse('edit_enquiry', args=[self.enquiry.id]))
        request.user = other_user
        with self.assertRaises(Http404):
            edit_enquiry(request, self.enquiry.id)


class DeleteEnquiryViewTests(TestCase):
    """ Test cases for the delete_enquiry view. """

    def setUp(self):
        """ Set up test data before each test method execution. """
        # Create a test user and log them in
        self.user = get_user_model().objects.create_user(username='testuser', password='testpassword')
        self.client.login(username='testuser', password='testpassword')

        # Create a sample enquiry associated with the logged-in user
        self.enquiry = Enquiry.objects.create(
            name='Test Enquiry',
            email='test@example.com',
            message='This is a test enquiry.',
            date_sent=timezone.now(),
            replied_to=False,
            user_profile=self.user.userprofile
        )

    def test_delete_enquiry_success(self):
        """ Test POST request to delete an existing enquiry. """
        # Issue a POST request to delete the enquiry
        response = self.client.post(reverse('delete_enquiry', args=[self.enquiry.id]))

        # Check if the enquiry is deleted from the database
        self.assertFalse(Enquiry.objects.filter(id=self.enquiry.id).exists())

        # Check if the user is redirected to 'profile' after deletion
        self.assertRedirects(response, reverse('profile'))

        # Check if success message is displayed
        messages = list(get_messages(response.wsgi_request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(str(messages[0]), 'Enquiry deleted successfully.')


class ContactProtectionTests(TestCase):
    """ Rate limiting, locked email and POST-only delete (SEC8, COR4, COR12). """

    def setUp(self):
        self.form = {'name': 'Visitor', 'email': 'visitor@example.com',
                     'message': 'Hello there.'}

    def test_rate_limit_after_five_enquiries(self):
        for _ in range(5):
            self.client.post(reverse('contact'), self.form, REMOTE_ADDR='203.0.113.9')
        response = self.client.post(reverse('contact'), self.form, REMOTE_ADDR='203.0.113.9')

        self.assertRedirects(response, reverse('contact'), fetch_redirect_response=False)
        self.assertEqual(Enquiry.objects.count(), 5)
        self.assertEqual(len(mail.outbox), 5)

    def test_logged_in_user_cannot_change_their_email(self):
        user = get_user_model().objects.create_user(
            username='member', password='pw', email='member@example.com')
        self.client.force_login(user)

        self.client.post(reverse('contact'), dict(self.form, email='forged@example.com'))

        self.assertEqual(Enquiry.objects.get().email, 'member@example.com')

    def test_mail_failure_keeps_enquiry_and_shows_success(self):
        """ The enquiry is saved, so the visitor shouldn't be told to resend. """
        from unittest.mock import patch
        import smtplib
        with patch('contact.views.send_mail',
                   side_effect=smtplib.SMTPException('mail down')), \
                self.assertLogs('contact.views', level='ERROR'):
            response = self.client.post(reverse('contact'), self.form)
        self.assertRedirects(response, reverse('contact_success'))
        self.assertEqual(Enquiry.objects.count(), 1)

    def test_delete_enquiry_get_is_not_allowed(self):
        """ GET used to crash with a missing template (500). """
        user = get_user_model().objects.create_user(username='member', password='pw')
        enquiry = Enquiry.objects.create(
            name='M', email='m@example.com', message='Hi',
            user_profile=user.userprofile)
        self.client.force_login(user)

        response = self.client.get(reverse('delete_enquiry', args=[enquiry.id]))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Enquiry.objects.filter(pk=enquiry.pk).exists())

    def test_edit_enquiry_shows_success_message(self):
        user = get_user_model().objects.create_user(username='member', password='pw')
        enquiry = Enquiry.objects.create(
            name='M', email='m@example.com', message='Hi',
            user_profile=user.userprofile)
        self.client.force_login(user)

        response = self.client.post(
            reverse('edit_enquiry', args=[enquiry.id]),
            {'name': 'M', 'email': 'm@example.com', 'message': 'Updated'})

        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn('Enquiry updated.', messages)
