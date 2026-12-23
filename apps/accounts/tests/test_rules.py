"""Account rules for unusual moments."""

from datetime import timedelta

from django.core import mail
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.forms import ProfileForm
from apps.accounts.services import resend_verification_email
from apps.accounts.signals import _details
from apps.core.testing import form_error, make_user


class AccountRuleTests(TestCase):
    def test_birthday_is_in_the_past(self):
        data = {"date_of_birth": timezone.localdate() + timedelta(days=1)}
        form = ProfileForm(data, instance=make_user())
        self.assertIn("in the past", form_error(form, "date_of_birth"))

    def test_link_is_sent_again_only_after_a_while(self):
        user, request = make_user(is_email_verified=False), RequestFactory().get("/")
        for sent in (1, 1):
            resend_verification_email(user, request)
            self.assertEqual(len(mail.outbox), sent)
        user.email_tokens.update(created_at=timezone.now() - timedelta(minutes=5))
        resend_verification_email(user, request)
        self.assertEqual(len(mail.outbox), 2)

    def test_login_without_a_browser_has_no_details(self):
        self.assertEqual(_details(None), {})

    def test_sign_up_page_sends_a_logged_in_person_on(self):
        self.client.force_login(make_user())
        answer = self.client.get(reverse("accounts:signup"))
        self.assertRedirects(
            answer, reverse("accounts:dashboard"), fetch_redirect_response=False
        )
