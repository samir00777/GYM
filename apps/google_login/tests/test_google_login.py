"""Login with Google. No test talks to Google: urlopen is replaced by ready answers."""

import base64
import io
import json
import time
import urllib.error
from importlib import import_module
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.apps import apps as registry
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import TwoFactorDevice
from apps.core.legal import load_drafts
from apps.core.models import ConsentRecord, LegalDocument
from apps.core.testing import PASSWORD, make_member, make_user
from apps.google_login import google
from apps.google_login.models import GoogleAccount
from apps.members.services import anonymise_member, export_member_data

User = get_user_model()
START, CALLBACK = reverse("google_login:start"), reverse("google_login:callback")
FINISH, LOGIN = reverse("google_login:finish"), reverse("accounts:login")
PROFILE, HOME = reverse("accounts:profile"), reverse("accounts:dashboard")
KEYS = {"GOOGLE_CLIENT_ID": "our-id", "GOOGLE_CLIENT_SECRET": "our-secret"}
DETAILS = {
    "name": "Asha Rao",
    "phone": "98765 43210",
    "date_of_birth": "1995-04-02",
    "terms": "on",
}


def member_with(email):
    """make_member() takes details of the profile, so the address is set here."""
    member = make_member()
    User.objects.filter(pk=member.user_id).update(email=email)
    member.user.refresh_from_db()
    return member


def token_answer(**claims):
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return io.BytesIO(json.dumps({"id_token": f"head.{body}.signature"}).encode())


@override_settings(**KEYS)
class GoogleTests(TestCase):
    def start(self, **data):
        """Press the button. Returns what the address of Google says."""
        answer = self.client.post(START, data)
        self.assertEqual(answer.status_code, 302)
        self.assertTrue(answer.url.startswith(google.LOGIN_URL))
        return {
            name: value[0]
            for name, value in parse_qs(urlsplit(answer.url).query).items()
        }

    def come_back(self, asked=None, follow=True, **claims):
        """Google sends the person back and answers the question of the server."""
        asked = asked or self.start()
        answer = token_answer(
            **{
                "iss": "https://accounts.google.com",
                "aud": "our-id",
                "exp": time.time() + 3600,
                "nonce": asked["nonce"],
                "sub": "1001",
                "email": "Asha.Rao@gmail.com",
                "email_verified": True,
                "name": "Asha Rao",
                **claims,
            }
        )
        with mock.patch(
            "apps.google_login.google.urllib.request.urlopen", return_value=answer
        ) as self.opened:
            return self.client.get(
                CALLBACK, {"state": asked["state"], "code": "abc"}, follow=follow
            )

    def is_logged_in(self, user):
        return self.client.session.get("_auth_user_id") == str(user.pk)

    # The button

    def test_button_is_hidden_without_keys(self):
        for page in (LOGIN, reverse("accounts:signup")):
            self.assertContains(self.client.get(page), START)
            with override_settings(GOOGLE_CLIENT_SECRET=""):
                self.assertNotContains(self.client.get(page), START)
        with override_settings(GOOGLE_CLIENT_ID=""):
            self.assertEqual(self.client.post(START).status_code, 404)

    def test_what_google_is_asked(self):
        asked = self.start()
        self.assertEqual(asked["redirect_uri"], f"http://testserver{CALLBACK}")
        self.assertEqual(asked["scope"], "openid email profile")
        self.assertEqual(asked["code_challenge_method"], "S256")
        self.assertNotIn("our-secret", str(asked))
        self.assertEqual(self.client.get(START).status_code, 405)
        self.come_back(asked)
        sent = parse_qs(self.opened.call_args.args[0].data.decode())
        self.assertEqual(sent["client_secret"], ["our-secret"])
        self.assertEqual(sent["redirect_uri"], [f"http://testserver{CALLBACK}"])

    def test_welcome_card_is_for_visitors(self):
        card = 'id="google-welcome"'
        self.assertContains(self.client.get("/"), card)
        page = self.client.get("/faq/")
        self.assertContains(page, card)
        self.assertContains(page, 'name="next" value="/faq/"')
        page = self.client.get("/", headers={"accept-language": "hi"})
        self.assertContains(page, "Google के साथ जारी रखें")
        self.assertNotContains(self.client.get(LOGIN), card)
        with override_settings(GOOGLE_CLIENT_SECRET=""):
            self.assertNotContains(self.client.get("/"), card)
        self.client.force_login(make_member().user)
        self.assertNotContains(self.client.get("/"), card)

    # Somebody new

    def test_new_member(self):
        page = self.come_back(self.start(next="/classes/"))
        self.assertRedirects(page, FINISH)
        self.assertContains(page, "asha.rao@gmail.com")
        self.assertContains(page, 'value="Asha Rao"')
        self.assertNotContains(page, "password1")
        self.assertFalse(User.objects.exists())
        page = self.client.post(FINISH, {**DETAILS, "terms": ""})
        self.assertContains(page, "Please agree to the terms")
        answer = self.client.post(FINISH, {**DETAILS, "offers": "on"})
        self.assertRedirects(answer, "/classes/", fetch_redirect_response=False)
        user = User.objects.get()
        self.assertTrue(self.is_logged_in(user))
        self.assertEqual((user.email, user.role), ("asha.rao@gmail.com", "MEMBER"))
        self.assertEqual((user.first_name, user.phone), ("Asha", "9876543210"))
        self.assertTrue(user.is_email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(user.google.google_id, "1001")
        self.assertEqual(ConsentRecord.objects.filter(user=user).count(), 3)
        self.assertTrue(user.member_profile.member_code)

    def test_finish_page_needs_google_first(self):
        self.assertRedirects(self.client.get(FINISH), LOGIN)
        self.come_back()
        make_user(email="asha.rao@gmail.com")  # Made in another tab
        self.assertRedirects(self.client.post(FINISH, DETAILS), LOGIN)
        self.assertEqual(User.objects.count(), 1)
        self.client.force_login(User.objects.get())
        answer = self.client.get(FINISH)
        self.assertRedirects(answer, HOME, fetch_redirect_response=False)

    # Somebody we know

    def test_same_email_is_connected_and_then_found_by_its_number(self):
        user = member_with("asha.rao@gmail.com").user
        answer = self.come_back(follow=False)
        self.assertRedirects(answer, HOME, fetch_redirect_response=False)
        self.assertTrue(self.is_logged_in(user))
        user.refresh_from_db()
        self.assertTrue(user.has_usable_password())
        self.client.logout()
        self.come_back(email="new-name@gmail.com")
        self.assertTrue(self.is_logged_in(user))
        self.assertEqual(GoogleAccount.objects.count(), 1)

    def test_an_unconfirmed_account_loses_its_old_password(self):
        user = member_with("asha.rao@gmail.com").user
        User.objects.filter(pk=user.pk).update(is_email_verified=False)
        self.come_back()
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified and self.is_logged_in(user))
        self.assertFalse(user.check_password(PASSWORD))

    def test_other_mailbox_needs_the_old_login_first(self):
        user = member_with("asha@company.example").user
        page = self.come_back(email="asha@company.example")
        self.assertContains(page, "This email already has an account")
        self.assertFalse(self.is_logged_in(user))
        self.assertFalse(GoogleAccount.objects.exists())
        # A company that has its mail at Google is fine.
        self.come_back(email="asha@company.example", hd="company.example")
        self.assertTrue(self.is_logged_in(user))

    def test_closed_account(self):
        user = make_user(email="asha.rao@gmail.com", is_active=False)
        self.assertContains(self.come_back(), "This account is closed")
        self.assertFalse(self.is_logged_in(user))

    def test_second_step_still_counts(self):
        user = make_user("ADMIN", email="asha.rao@gmail.com")
        device = TwoFactorDevice.objects.create(user=user)
        TwoFactorDevice.objects.update(confirmed_at=device.created_at)
        answer = self.come_back(follow=False)
        self.assertRedirects(answer, reverse("accounts:two_factor_verify"))
        self.assertFalse(self.is_logged_in(user))

    # What can go wrong

    def test_only_the_browser_that_started_can_finish(self):
        asked = self.start()
        for state in ("", "wrong"):
            page = self.client.get(
                CALLBACK, {"state": state, "code": "abc"}, follow=True
            )
            self.assertContains(page, "Please try again")
        # The right state after a wrong one is used up too.
        self.assertContains(self.come_back(asked), "Please try again")
        self.opened.assert_not_called()

    def test_cancelled(self):
        asked = self.start()
        back = {"state": asked["state"], "error": "access_denied"}
        page = self.client.get(CALLBACK, back, follow=True)
        self.assertContains(page, "was cancelled")

    def test_too_late(self):
        asked = self.start()
        with mock.patch("apps.google_login.views.now", return_value=time.time() + 1000):
            self.assertContains(self.come_back(asked), "took too long")

    def test_answers_that_are_not_for_us(self):
        for claims in (
            {"iss": "https://evil.example"},
            {"aud": "another-website"},
            {"exp": time.time() - 5},
            {"nonce": "other"},
        ):
            with self.assertLogs("apps.google_login", "WARNING"):
                self.assertContains(self.come_back(**claims), "Google did not answer")
        page = self.come_back(email_verified=False)
        self.assertContains(page, "has not confirmed the email")
        self.assertNotIn("google_new_person", self.client.session)

    def test_google_is_down_or_refuses(self):
        refused = urllib.error.HTTPError(
            "", 401, "", {}, io.BytesIO(b'{"error": "invalid_client"}')
        )
        silent = urllib.error.HTTPError("", 500, "", {}, io.BytesIO(b"oops"))
        for problem, word in (
            (refused, "invalid_client"),
            (silent, "status 500"),
            (TimeoutError(), "TimeoutError"),
        ):
            asked = self.start()
            with (
                mock.patch(
                    "apps.google_login.google.urllib.request.urlopen",
                    side_effect=problem,
                ),
                self.assertLogs("apps.google_login", "ERROR") as log,
            ):
                page = self.client.get(
                    CALLBACK, {"state": asked["state"], "code": "abc"}, follow=True
                )
            self.assertContains(page, "Google did not answer")
            self.assertIn(word, log.output[0])
            self.assertNotIn("our-secret", log.output[0])

    # Account settings

    def test_connect_and_disconnect(self):
        user = member_with("asha@company.example").user
        self.client.force_login(user)
        self.assertContains(self.client.get(PROFILE), "Connect Google")
        self.assertContains(self.come_back(), "You can now log in with Google")
        self.assertContains(self.come_back(), "You can now log in with Google")
        page = self.come_back(sub="2002")
        self.assertContains(page, "uses another Google account")
        self.assertContains(page, "Disconnect")
        self.client.post(reverse("google_login:disconnect"))
        self.assertFalse(GoogleAccount.objects.exists())

    def test_one_google_account_opens_one_account(self):
        first = member_with("first@example.com").user
        GoogleAccount.objects.create(user=first, google_id="1001", email="a@gmail.com")
        self.client.force_login(member_with("second@example.com").user)
        page = self.come_back()
        self.assertContains(page, "already belongs to another account")
        self.assertIn("a@gmail.com", str(first.google))

    def test_first_password(self):
        user = make_member().user
        user.set_unusable_password()
        user.save()
        GoogleAccount.objects.create(user=user, google_id="1001", email="a@gmail.com")
        self.client.force_login(user)
        url = reverse("google_login:set_password")
        self.assertContains(self.client.get(PROFILE), url)
        self.assertRedirects(
            self.client.post(reverse("google_login:disconnect")), url
        )
        self.assertTrue(GoogleAccount.objects.exists())
        new = {"new_password1": PASSWORD, "new_password2": PASSWORD}
        self.assertRedirects(self.client.post(url, new), PROFILE)
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))
        self.assertRedirects(
            self.client.get(url), reverse("accounts:password_change")
        )

    def test_account_without_password_can_be_closed(self):
        member = member_with("asha.rao@gmail.com")
        member.user.set_unusable_password()
        member.user.save()
        GoogleAccount.objects.create(
            user=member.user, google_id="1001", email="asha.rao@gmail.com"
        )
        self.client.force_login(member.user)
        url = reverse("members:delete_account")
        page = self.client.post(url, {"password": "x@example.com", "confirm": "on"})
        self.assertContains(page, "That is not your email address")
        self.client.post(url, {"password": "Asha.Rao@gmail.com", "confirm": "on"})
        member.user.refresh_from_db()
        self.assertFalse(member.user.is_active)
        self.assertFalse(GoogleAccount.objects.exists())

    def test_export_and_anonymise_know_the_connection(self):
        member = make_member()
        GoogleAccount.objects.create(
            user=member.user, google_id="1001", email="a@gmail.com"
        )
        self.assertIn("a@gmail.com", str(export_member_data(member)))
        anonymise_member(member)
        self.assertFalse(GoogleAccount.objects.exists())

    def test_admin_list_is_read_only(self):
        user = make_member().user
        GoogleAccount.objects.create(user=user, google_id="1001", email="a@gmail.com")
        self.client.force_login(
            User.objects.create_superuser("boss@example.com", PASSWORD)
        )
        listed = reverse("admin:google_login_googleaccount_changelist")
        self.assertContains(self.client.get(listed), "a@gmail.com")
        add = reverse("admin:google_login_googleaccount_add")
        self.assertEqual(self.client.get(add).status_code, 403)


class PrivacyNoticeTests(TestCase):
    def test_new_version_says_what_google_does(self):
        migration = import_module("apps.google_login.migrations.0002_privacy_notice")
        load_drafts()
        privacy = LegalDocument.objects.filter(kind="privacy", language="en")
        self.assertIn(migration.LINE, privacy.get().body)  # New sites have it already.
        migration.add_line(registry, None)
        self.assertEqual(privacy.count(), 1)
        privacy.update(body=privacy.get().body.replace(migration.LINE, ""))
        migration.add_line(registry, None)
        old, new = privacy.order_by("version")
        self.assertEqual((old.is_current, new.is_current), (False, True))
        self.assertIn(migration.LINE, new.body)
        self.assertNotIn(migration.LINE, old.body)
        self.assertFalse(new.is_important)
