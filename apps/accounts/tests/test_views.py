import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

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
    "date_of_birth": "1995-04-02",
    "terms": "on",
}


class AccountsViewTests(TestCase):
    def test_sign_up_verify_and_log_in(self):
        self.assertEqual(self.client.get(SIGNUP).status_code, 200)
        with self.captureOnCommitCallbacks(execute=True):
            page = self.client.post(SIGNUP, NEW_USER)
        self.assertContains(page, "asha@example.com")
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

    def log_in(self, email, password=PASSWORD, minutes=0, **headers):
        """Try to log in, so many minutes from now. True when it worked."""
        later = timezone.now() + timedelta(minutes=minutes)
        with patch("django.utils.timezone.now", return_value=later):
            self.answer = self.client.post(
                LOGIN, {"username": email, "password": password}, headers=headers
            )
        done = self.answer.status_code == 302
        if done:
            self.client.logout()
        return done

    def test_wrong_password_is_logged_and_limited(self):
        """Five wrong tries wait a minute, ten wait 15 minutes. Then all is forgotten."""
        user = make_user()
        for _ in range(5):
            self.log_in(user.email, "wrong")
        self.assertEqual(
            LoginActivity.objects.filter(user=user, success=False).count(), 5
        )
        self.assertFalse(self.log_in(user.email))
        self.assertContains(self.answer, "Too many wrong tries. Wait 1 minute")
        for minutes in (2, 4, 6, 8, 10):
            self.log_in(user.email, "wrong", minutes)
        self.assertFalse(self.log_in(user.email, minutes=12))
        self.assertContains(self.answer, "Wait 13 minutes")
        self.assertTrue(self.log_in(user.email, minutes=26))
        self.log_in(user.email, "wrong", 27)
        self.assertTrue(self.log_in(user.email, minutes=27))

    def test_b2_one_wifi_cannot_lock_everybody(self):
        locked, other = make_user(), make_user("ADMIN")
        for number in range(12):
            self.log_in(locked.email, "wrong", minutes=number * 16)
            self.log_in(f"nobody{number}@example.com", "wrong", minutes=number * 16)
        self.assertFalse(self.log_in(locked.email, minutes=11 * 16 + 1))
        self.assertTrue(self.log_in(other.email, minutes=11 * 16 + 1))

    def test_unknown_account_gives_the_same_answers(self):
        user = make_user()
        texts = []
        for email in (user.email, "nobody@example.com"):
            answers = []
            for _ in range(6):
                self.log_in(email, "wrong")
                answers.append(str(self.answer.context["form"].errors))
            texts.append(answers)
        self.assertEqual(*texts)

    def test_hundred_wrong_tries_stop_an_address(self):
        user = make_user()
        for number in range(100):
            self.log_in(f"nobody{number}@example.com", "wrong")
        self.assertFalse(self.log_in(user.email))
        self.assertTrue(self.log_in(user.email, minutes=16))

    def test_owner_gets_one_warning_after_twenty_wrong_tries(self):
        user = make_user()
        with self.captureOnCommitCallbacks(execute=True):
            for number in range(22):
                self.log_in(user.email, "wrong", minutes=number * 16)
        self.assertEqual([letter.to for letter in mail.outbox], [[user.email]])
        self.assertIn("20 times", mail.outbox[0].body)

    def test_admin_panel_has_its_own_login_page_with_the_same_rules(self):
        answer = self.client.get("/admin/", follow=True)
        self.assertEqual(answer.redirect_chain[-1][0], "/admin/login/?next=/admin/")
        admin = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.post(
            answer.redirect_chain[-1][0],
            {
                "username": admin.email,
                "password": PASSWORD,
                "next": "/admin/",
            },
        )
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.client.force_login(make_user("BRANCH_MANAGER"))
        self.assertEqual(self.client.get("/admin/", follow=True).status_code, 403)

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
        with self.captureOnCommitCallbacks(execute=True):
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
