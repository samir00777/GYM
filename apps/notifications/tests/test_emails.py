"""The emails that people get by themselves: welcome, thank you and the invoice."""

import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.services import send_verification_email, send_welcome
from apps.billing.models import Payment
from apps.billing.services import fulfil_payment
from apps.core.forms import form_stamp
from apps.core.models import ContactMessage
from apps.core.testing import make_branch, make_member, make_user
from apps.enquiries.models import Enquiry
from apps.notifications import services
from apps.notifications.channels import has_mailbox

SMTP = "django.core.mail.backends.smtp.EmailBackend"


@override_settings(SITE_URL="https://gym.example")
class PeopleEmailTests(TestCase):
    def letters(self, address):
        return [letter for letter in mail.outbox if letter.to == [address]]

    def test_welcome_after_the_address_is_confirmed_and_only_once(self):
        user = make_member().user
        get_user_model().objects.filter(pk=user.pk).update(
            is_email_verified=False, first_name="Asha"
        )
        user.refresh_from_db()
        send_welcome(user)
        self.assertEqual(mail.outbox, [])
        with self.captureOnCommitCallbacks(execute=True):
            request = self.client.get("/").wsgi_request
            link = send_verification_email(user, request)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.get(re.sub("^http://[^/]+", "", link))
        (letter,) = mail.outbox
        self.assertEqual(letter.subject, "Welcome to GainzFit")
        html = letter.alternatives[0][0]
        for text in (letter.body, html):
            self.assertIn("Asha", text)
            self.assertIn(f"https://gym.example{reverse('billing:plans')}", text)
        user.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            send_welcome(user)
            send_welcome(make_user("TRAINER"))
        self.assertEqual(len(mail.outbox), 1)

    def test_thank_you_for_a_message_repeats_nothing_that_was_typed(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("core:contact"),
                {
                    "name": "Win a prize",
                    "email": "asha@example.com",
                    "phone": "9876543210",
                    "topic": ContactMessage.Topic.values[0],
                    "message": "Visit evil.example now, it is free.",
                    "opened": form_stamp(10),
                },
            )
        message = ContactMessage.objects.get()
        (letter,) = self.letters("asha@example.com")
        self.assertIn(message.reference, letter.body)
        for text in (letter.body, letter.alternatives[0][0]):
            self.assertNotIn("prize", text)
            self.assertNotIn("evil", text)

    def test_thank_you_for_an_enquiry(self):
        branch = make_branch()
        form = {
            "name": "Asha",
            "phone": "9876543210",
            "email": "asha@example.com",
            "branch": branch.pk,
            "interest": Enquiry.Interest.values[0],
            "preferred_time": "ANY",
            "source": Enquiry.Source.values[0],
            "opened": form_stamp(10),
        }
        with self.captureOnCommitCallbacks(execute=True):
            page = self.client.post(reverse("enquiries:create"), form)
        self.assertRedirects(page, reverse("enquiries:thanks"))
        (letter,) = self.letters("asha@example.com")
        self.assertIn(str(branch), letter.body)

    def test_one_email_with_the_invoice_for_a_payment(self):
        member = make_member()
        with self.captureOnCommitCallbacks(execute=True):
            payment = Payment.objects.create(
                member=member, purpose="CLASS_PACK", amount=1180, gst_amount=180
            )
            Payment.objects.filter(pk=payment.pk).update(status="PAID")
            with patch.dict("apps.billing.services._FULFIL", CLASS_PACK=lambda payment: None):
                fulfil_payment(payment)
        (letter,) = self.letters(member.user.email)
        self.assertIn("Thank you", letter.subject)
        self.assertIn("₹1,180", letter.body)
        self.assertEqual(letter.attachments[0][2], "application/pdf")
        self.assertTrue(member.user.notifications.filter(title="Payment received"))


class TestAddressTests(TestCase):
    def test_which_addresses_have_a_mailbox(self):
        for address in ("asha@gmail.com", "a@example.community", "a@test.in"):
            self.assertTrue(has_mailbox(address), address)
        for address in ("a@example.com", "a@gainzfit.test", "a@gym.vercel.app"):
            self.assertFalse(has_mailbox(address), address)

    def test_a_real_mail_server_gets_no_test_address(self):
        fake = services.queue_message("email", "a@gainzfit.test", "Hi", "Text")
        real = services.queue_message("email", "asha@gmail.com", "Hi", "Text")
        send = "django.core.mail.backends.smtp.EmailBackend.send_messages"
        with override_settings(EMAIL_BACKEND=SMTP), patch(send) as sent:
            for letter in (fake, real):
                self.assertTrue(services.send_delivery(letter))
        ((letters,), _) = sent.call_args
        self.assertEqual([letter.to for letter in letters], [["asha@gmail.com"]])
        self.assertEqual(sent.call_count, 1)
        fake.refresh_from_db()
        self.assertEqual(fake.provider_id, "not sent: test address")
