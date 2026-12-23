"""Account rules for unusual moments."""

from datetime import timedelta
from io import BytesIO
from unittest import mock

from django.core import mail
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.forms import ProfileForm
from apps.accounts.models import User
from apps.accounts.services import resend_verification_email
from apps.accounts.signals import _details
from apps.core.testing import form_error, make_user


def picture():
    buffer = BytesIO()
    Image.new("RGB", (20, 20)).save(buffer, "PNG")
    return SimpleUploadedFile("me.png", buffer.getvalue(), "image/png")


class AccountRuleTests(TestCase):
    def test_birthday_is_in_the_past(self):
        data = {"date_of_birth": timezone.localdate() + timedelta(days=1)}
        form = ProfileForm(data, instance=make_user())
        self.assertIn("in the past", form_error(form, "date_of_birth"))

    def test_link_is_sent_again_only_after_a_while(self):
        user, request = make_user(is_email_verified=False), RequestFactory().get("/")
        for sent, minutes in ((1, 0), (1, 5), (2, 0)):
            with self.captureOnCommitCallbacks(execute=True):
                resend_verification_email(user, request)
            self.assertEqual(len(mail.outbox), sent)
            created_at = timezone.now() - timedelta(minutes=minutes)
            user.email_tokens.update(created_at=created_at)

    def test_login_without_a_browser_has_no_details(self):
        self.assertEqual(_details(None), {})

    def test_sign_up_page_sends_a_logged_in_person_on(self):
        self.client.force_login(make_user())
        answer = self.client.get(reverse("accounts:signup"))
        self.assertRedirects(
            answer, reverse("accounts:dashboard"), fetch_redirect_response=False
        )

    def test_a_replaced_or_removed_photo_is_gone(self):
        user, url = make_user(), reverse("accounts:profile")
        self.client.force_login(user)
        data = {"name": "Meera Joshi", "phone": "", "preferred_language": "en"}
        storage = InMemoryStorage()
        with mock.patch.object(User._meta.get_field("avatar"), "storage", storage):
            names = []
            for change in ({"avatar": picture()}, {"avatar": picture()}, {}):
                with self.captureOnCommitCallbacks(execute=True):
                    self.client.post(url, {**data, **change})
                names.append(User.objects.get(pk=user.pk).avatar.name)
            first, second, kept = names
            self.assertFalse(storage.exists(first))
            self.assertEqual(second, kept)
            self.assertTrue(storage.exists(second))
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(url, {**data, "avatar-clear": "on"})
            self.assertEqual(User.objects.get(pk=user.pk).avatar.name, "")
            self.assertFalse(storage.exists(second))
