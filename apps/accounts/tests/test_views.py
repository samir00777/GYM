import re
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import LoginActivity, User
from apps.billing.models import Referral
from apps.core.testing import PASSWORD, make_member, make_user

LOGIN = "/accounts/login/"
SIGNUP = "/accounts/signup/"
NEW_USER = {
    "name": "Asha Rao Patil",
    "email": "Asha@Example.com",
    "phone": "98765 43210",
    "password1": PASSWORD,
    "password2": PASSWORD,
}


class AccountsViewTests(TestCase):
    def test_sign_up_verify_and_log_in(self):
        self.assertEqual(self.client.get(SIGNUP).status_code, 200)
        self.assertContains(self.client.post(SIGNUP, NEW_USER), "asha@example.com")
        user = User.objects.get()
        self.assertEqual((user.first_name, user.last_name), ("Asha", "Rao Patil"))
        self.assertEqual((user.role, user.phone), ("MEMBER", "9876543210"))

        credentials = {"username": "asha@example.com", "password": PASSWORD}
        self.assertContains(
            self.client.post(LOGIN, credentials), "Confirm your email first"
        )

        link = re.search(
            r"http://testserver(/accounts/verify/\S+)", mail.outbox[0].body
        )[1]
        self.assertRedirects(self.client.get(link), LOGIN)
        response = self.client.post(LOGIN, credentials)
        self.assertRedirects(
            response, reverse("accounts:dashboard"), fetch_redirect_response=False
        )

    def test_verification_link_works_once(self):
        user = make_user(is_email_verified=False)
        token = user.email_tokens.create()
        url = reverse("accounts:verify_email", args=[token.token])
        self.client.get(url)
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)
        self.assertContains(self.client.get(url, follow=True), "already confirmed")
        bad = reverse("accounts:verify_email", args=["wrong"])
        self.assertContains(self.client.get(bad, follow=True), "not valid any more")

    def test_sign_up_rejects_bad_input(self):
        make_user(email="asha@example.com")
        self.assertContains(
            self.client.post(SIGNUP, NEW_USER), "already has an account"
        )
        response = self.client.post(
            SIGNUP, {**NEW_USER, "email": "b@example.com", "phone": "1"}
        )
        self.assertContains(response, "10-digit")
        self.assertContains(self.client.post(SIGNUP, {}), "This field is required.")
        self.assertEqual(User.objects.count(), 1)

    def test_sign_up_cannot_choose_a_role(self):
        self.client.post(SIGNUP, {**NEW_USER, "role": "ADMIN", "is_staff": "on"})
        user = User.objects.get()
        self.assertEqual((user.role, user.is_staff), ("MEMBER", False))

    def test_referral_code_is_remembered(self):
        referrer = make_member()
        response = self.client.post(SIGNUP, {**NEW_USER, "referral_code": "NOPE"})
        self.assertContains(response, "We do not know this code")
        self.client.post(
            SIGNUP, {**NEW_USER, "referral_code": referrer.referral_code.lower()}
        )
        self.assertEqual(Referral.objects.get().referrer, referrer)

    def test_each_role_lands_on_its_own_page(self):
        pages = {
            "MEMBER": "members:dashboard",
            "TRAINER": "trainers:dashboard",
            "FRONT_DESK": "administration:dashboard",
            "BRANCH_MANAGER": "administration:dashboard",
            "ADMIN": "administration:dashboard",
        }
        for role, page in pages.items():
            self.client.force_login(make_user(role))
            response = self.client.get(reverse("accounts:dashboard"))
            self.assertRedirects(response, reverse(page), fetch_redirect_response=False)

    def test_wrong_password_is_logged_and_limited(self):
        user = make_user()
        wrong = {"username": user.email, "password": "wrong"}
        for _ in range(10):
            self.client.post(LOGIN, wrong)
        self.assertEqual(
            LoginActivity.objects.filter(user=user, success=False).count(), 10
        )
        response = self.client.post(LOGIN, {**wrong, "password": PASSWORD})
        self.assertContains(response, "Too many wrong tries")

    def test_login_ignores_next_on_another_site(self):
        user = make_user()
        data = {
            "username": user.email,
            "password": PASSWORD,
            "next": "https://evil.example/",
        }
        response = self.client.post(LOGIN, data)
        self.assertRedirects(
            response, reverse("accounts:dashboard"), fetch_redirect_response=False
        )

    def test_logout_needs_post(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("accounts:logout")), "/")

    def test_profile(self):
        url = reverse("accounts:profile")
        self.assertRedirects(self.client.get(url), f"{LOGIN}?next={url}")
        user = make_user()
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code, 200)
        data = {
            "name": "Meera Joshi",
            "phone": "9876543210",
            "preferred_language": "hi",
        }
        fake = SimpleUploadedFile("me.png", b"not an image", content_type="image/png")
        self.assertEqual(
            self.client.post(url, {**data, "avatar": fake}).status_code, 200
        )
        self.assertRedirects(self.client.post(url, {**data, "role": "ADMIN"}), url)
        user.refresh_from_db()
        self.assertEqual((user.first_name, user.role), ("Meera", "MEMBER"))
        self.assertContains(self.client.get("/"), '<html lang="hi"')

    def test_password_reset_and_change(self):
        user = make_user()
        for name in (
            "password_reset",
            "password_reset_done",
            "password_reset_complete",
        ):
            self.assertEqual(
                self.client.get(reverse(f"accounts:{name}")).status_code, 200
            )
        self.client.post(reverse("accounts:password_reset"), {"email": user.email})
        link = re.search(r"http://testserver(/\S+)", mail.outbox[0].body)[1]
        response = self.client.get(link, follow=True)
        self.assertContains(response, "Choose a new password")
        new = {"new_password1": "Another#Pass456", "new_password2": "Another#Pass456"}
        self.client.post(response.request["PATH_INFO"], new)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Another#Pass456"))
        self.client.force_login(user)
        self.assertEqual(
            self.client.get(reverse("accounts:password_change")).status_code, 200
        )

    def test_broken_mail_server_does_not_break_sign_up(self):
        with patch(
            "django.core.mail.backends.locmem.EmailBackend.send_messages",
            return_value=0,
        ):
            self.assertEqual(self.client.post(SIGNUP, NEW_USER).status_code, 200)
