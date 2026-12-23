"""B17: two-step login, invitations, login by email code and the end of sessions."""

import re
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

import pyotp
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts import middleware, services
from apps.accounts.models import (
    LoginActivity,
    LoginCode,
    RecoveryCode,
    StaffInvite,
    TwoFactorDevice,
    User,
)
from apps.administration.models import AuditLog
from apps.core.crypto import decrypt, encrypt
from apps.core.testing import (
    PASSWORD,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)

LOGIN = reverse("accounts:login")
CODE = reverse("accounts:login_code")
SETUP = reverse("accounts:two_factor_setup")
VERIFY = reverse("accounts:two_factor_verify")
CODES = reverse("accounts:two_factor_codes")
CONFIRM = reverse("accounts:confirm_password")
PEOPLE = reverse("accounts:staff")
INVITE = reverse("accounts:staff_invite")
REVENUE = reverse("administration:revenue")


class SafeLoginCase(TestCase):
    def setUp(self):
        cache.clear()
        self.branch = make_branch()

    def at(self, **later):
        """The clock of the site, so much later."""
        now = timezone.now() + timedelta(**later)
        return mock.patch("django.utils.timezone.now", return_value=now)

    def log_in(self, user, next_url=""):
        data = {"username": user.email, "password": PASSWORD, "next": next_url}
        return self.client.post(LOGIN, data)

    def connect(self, user):
        """An account with a phone, whose codes were not used yet."""
        return TwoFactorDevice.objects.create(user=user, confirmed_at=timezone.now())

    def app_code(self, device, **later):
        when = timezone.now() + timedelta(**later)
        return pyotp.TOTP(device.key()).at(when)

    def mails(self, call):
        with self.captureOnCommitCallbacks(execute=True):
            result = call()
        return result


class TwoStepTests(SafeLoginCase):
    def test_d2_code_works_once_and_for_two_steps(self):
        device = self.connect(make_user("ADMIN"))
        older, last, now = (self.app_code(device, seconds=s) for s in (-60, -30, 0))
        self.assertFalse(device.verify(older))
        self.assertTrue(device.verify(last))
        self.assertFalse(device.verify(last))
        self.assertTrue(device.verify(now))
        self.assertFalse(device.verify(now))
        self.assertFalse(device.verify(last))
        same = TwoFactorDevice.objects.get(pk=device.pk)
        self.assertFalse(same.verify(now))
        same.last_step = 0  # Another process that read the row a moment earlier.
        self.assertFalse(same.verify(now))

    def test_secret_is_encrypted_and_survives_a_new_secret_key(self):
        device = self.connect(make_user("ADMIN"))
        self.assertEqual(len(device.key()), 32)
        self.assertNotIn(device.key(), device.secret)
        with override_settings(
            SECRET_KEY="new", SECRET_KEY_FALLBACKS=[settings.SECRET_KEY]
        ):
            self.assertEqual(len(device.key()), 32)
            self.assertEqual(decrypt(encrypt("x")), "x")
        with override_settings(SECRET_KEY="new", SECRET_KEY_FALLBACKS=[]):
            self.assertEqual(device.key(), "")
            self.assertFalse(device.verify("123456"))

    def test_login_asks_for_the_second_step(self):
        user = make_user("BRANCH_MANAGER", home_branch=self.branch)
        device = self.connect(user)
        response = self.log_in(user, REVENUE)
        self.assertRedirects(response, VERIFY)
        # The password alone opens nothing.
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(REVENUE).status_code, 302)
        page = self.client.post(VERIFY, {"code": "000000"})
        self.assertContains(page, "wrong, too old or already used")
        self.assertFalse(LoginActivity.objects.latest("pk").success)
        code = self.app_code(device)
        response = self.client.post(VERIFY, {"code": f"{code[:3]} {code[3:]}"})
        self.assertRedirects(response, REVENUE)
        self.assertRedirects(
            self.client.get(VERIFY),
            reverse("accounts:dashboard"),
            fetch_redirect_response=False,
        )
        # The same code again, on another computer.
        self.client.logout()
        self.log_in(user)
        page = self.client.post(VERIFY, {"code": code})
        self.assertContains(page, "already used")

    def test_second_step_has_a_time_limit_and_ends_with_a_new_password(self):
        user = make_user("ADMIN")
        device = self.connect(user)
        self.log_in(user)
        with self.at(minutes=11):
            response = self.client.get(VERIFY)
        self.assertRedirects(response, LOGIN)
        self.log_in(user)
        user.set_password("Another#Pass456")
        user.save()
        response = self.client.post(VERIFY, {"code": self.app_code(device)})
        self.assertRedirects(response, LOGIN)
        self.client.logout()
        self.assertRedirects(self.client.get(VERIFY), LOGIN)

    def test_five_wrong_codes_stop_and_warn_the_owner(self):
        user = make_user("ADMIN")
        device = self.connect(user)
        self.log_in(user)
        self.mails(
            lambda: [self.client.post(VERIFY, {"code": "000000"}) for _ in range(5)]
        )
        page = self.client.post(VERIFY, {"code": self.app_code(device)})
        self.assertContains(page, "Too many wrong codes. Wait 15 minutes")
        self.assertEqual([m.to for m in mail.outbox], [[user.email]])
        self.assertIn("may know your password", mail.outbox[0].subject)
        with self.at(minutes=16):
            self.log_in(user)
            code = pyotp.TOTP(device.key()).at(timezone.now())
            response = self.client.post(VERIFY, {"code": code})
            self.assertRedirects(
                response, reverse("accounts:dashboard"), fetch_redirect_response=False
            )

    def test_turn_on_get_codes_and_use_one(self):
        user = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(user)
        other = self.client_class()
        other.force_login(user)
        page = self.client.get(SETUP)
        self.assertContains(page, "data:image/svg+xml;base64,")
        self.assertIn("no-store", page["Cache-Control"])
        device = user.two_factor
        self.assertContains(page, device.key()[:4])
        self.assertContains(
            self.client.post(SETUP, {"code": "000000"}), "wrong, too old"
        )
        self.assertIsNone(services.two_factor_device(user))
        data = {"code": self.app_code(device), "next": reverse("members:list")}
        page = self.mails(lambda: self.client.post(SETUP, data))
        codes = page.context["codes"]
        self.assertEqual(len(set(codes)), 10)
        self.assertContains(page, f'href="{reverse("members:list")}"')
        self.assertEqual(mail.outbox[0].subject, "Two-step login is on")
        self.assertNotIn(codes[0], str(RecoveryCode.objects.values()))
        # This browser stays logged in, the other one does not.
        self.assertEqual(self.client.get(SETUP).status_code, 200)
        self.assertEqual(other.get(SETUP).status_code, 302)

        self.client.logout()
        self.log_in(user)
        page = self.client.get(f"{VERIFY}?recovery=1")
        self.assertContains(page, "Recovery code")
        response = self.mails(
            lambda: self.client.post(VERIFY, {"code": codes[0].lower()})
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("9 are left", mail.outbox[1].body)
        self.client.logout()
        self.log_in(user)
        page = self.client.post(VERIFY, {"code": codes[0]})
        self.assertContains(page, "already used")
        self.assertEqual(self.client.post(VERIFY, {"code": codes[1]}).status_code, 302)

        # New codes, and off again.
        self.assertContains(self.client.get(CODES), "New recovery codes")
        page = self.client.post(CODES, {"code": codes[2]})
        fresh = page.context["codes"]
        page = self.client.post(SETUP, {"code": codes[3]})
        self.assertContains(page, "wrong, too old")
        response = self.client.post(SETUP, {"code": fresh[0]})
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertFalse(RecoveryCode.objects.exists())
        self.assertRedirects(self.client.get(CODES), SETUP)
        states = AuditLog.objects.filter(model_name="TwoFactorDevice", actor=user)
        self.assertEqual(
            [entry.changes["two-step login"] for entry in states.order_by("pk")],
            ["on", "off"],
        )

    @override_settings(TWO_FACTOR_REQUIRED=True)
    def test_managers_and_admins_must_connect_a_phone(self):
        for role in ("BRANCH_MANAGER", "ADMIN"):
            user = make_user(role, home_branch=self.branch)
            self.client.force_login(user)
            for url in (REVENUE, reverse("core:home"), "/admin/"):
                response = self.client.get(url)
                self.assertRedirects(
                    response, f"{SETUP}?next={url.replace('/', '%2F')}"
                )
            self.assertContains(self.client.get(SETUP), "needed before you can open")
            part = self.client.get(REVENUE, headers={"HX-Request": "true"})
            self.assertEqual(part["HX-Redirect"], SETUP)
            code = self.app_code(user.two_factor)
            self.client.post(SETUP, {"code": code})
            self.assertEqual(self.client.get(REVENUE).status_code, 200)
            # Another phone: the account is closed until it is connected.
            response = self.client.post(
                SETUP, {"code": self.app_code(user.two_factor, seconds=-30)}
            )
            self.assertContains(response, "already used")
            codes = services.new_recovery_codes(user)
            response = self.client.post(SETUP, {"code": codes[0]})
            self.assertRedirects(response, SETUP)
            self.assertEqual(self.client.get(REVENUE).status_code, 302)
            self.client.post(reverse("accounts:logout"))
        for user in (
            make_user("FRONT_DESK", home_branch=self.branch),
            make_trainer(self.branch).user,
            make_member(self.branch).user,
        ):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)

    def test_members_have_no_second_step(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(SETUP).status_code, 403)
        self.client.logout()
        self.assertRedirects(self.client.get(SETUP), f"{LOGIN}?next={SETUP}")

    def test_session_from_before_the_phone_needs_the_code(self):
        user = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(user)
        device = self.connect(user)
        url = f"{SETUP}?next=/faq/"
        self.assertRedirects(self.client.get(url), f"{VERIFY}?next=%2Ffaq%2F")
        data = {"code": self.app_code(device), "next": "/faq/"}
        self.assertRedirects(self.client.post(VERIFY, data), "/faq/")

    def test_command_for_a_lost_phone(self):
        user = make_user("ADMIN")
        self.connect(user)
        out = StringIO()
        call_command("reset_two_step", user.email.upper(), stdout=out)
        self.assertIn("can connect a new phone", out.getvalue())
        self.assertIsNone(services.two_factor_device(user))
        with self.assertRaises(CommandError):
            call_command("reset_two_step", "nobody@example.com")


class SessionTests(SafeLoginCase):
    def test_staff_session_ends_after_twelve_hours(self):
        user = make_user("FRONT_DESK", home_branch=self.branch)
        self.log_in(user)
        url = reverse("administration:dashboard")
        with self.at(hours=11, minutes=50):
            self.assertEqual(self.client.get(url).status_code, 200)
        with self.at(hours=12, minutes=1):
            self.assertRedirects(self.client.get(url), f"{LOGIN}?next={url}")
        self.client.logout()
        member = make_member(self.branch).user
        self.log_in(member)
        with self.at(days=5):
            page = self.client.get(reverse("accounts:profile"))
            self.assertEqual(page.status_code, 200)

    def test_password_again_after_thirty_quiet_minutes(self):
        user = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.log_in(user)
        self.assertEqual(self.client.get(REVENUE).status_code, 200)
        with self.at(minutes=29):
            self.assertEqual(self.client.get(REVENUE).status_code, 200)
        with self.at(minutes=62):
            # The number at the bell is no visit, an open page is no secret.
            self.client.get(reverse("notifications:bell"))
            self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)
            for url in (REVENUE, "/admin/", PEOPLE, reverse("billing:refunds")):
                response = self.client.get(url)
                self.assertRedirects(
                    response, f"{CONFIRM}?next={url.replace('/', '%2F')}"
                )
            response = self.client.post(
                INVITE,
                {},
                headers={"Referer": f"http://testserver{INVITE}"},
                follow=True,
            )
            self.assertContains(response, "Your last step was not saved")
            page = self.client.post(CONFIRM, {"password": "wrong"})
            self.assertContains(page, "This password is wrong.")
            data = {"password": PASSWORD, "next": REVENUE}
            self.assertRedirects(self.client.post(CONFIRM, data), REVENUE)

    def test_typing_keeps_the_session_awake(self):
        user = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.log_in(user)
        for minutes in (20, 40, 60):
            with self.at(minutes=minutes):
                answer = self.client.get(reverse("accounts:still_here"))
                self.assertEqual(answer.status_code, 204)
        with self.at(minutes=80):
            self.assertEqual(self.client.get(REVENUE).status_code, 200)
        page = self.client.get(reverse("core:home"))
        self.assertContains(page, "data-still-here")

    def test_password_question_is_limited(self):
        user = make_user("ADMIN")
        self.log_in(user)
        for _ in range(5):
            self.client.post(CONFIRM, {"password": "wrong"})
        page = self.client.post(CONFIRM, {"password": PASSWORD})
        self.assertContains(page, "Too many wrong tries")

    def test_log_out_everywhere(self):
        member = make_member(self.branch)
        key = member.checkin_key()
        phone, computer = self.client_class(), self.client_class()
        for browser in (phone, computer):
            browser.force_login(member.user)
        profile = reverse("accounts:profile")
        self.assertContains(computer.get(profile), "Log out everywhere")
        url = reverse("accounts:logout_all")
        self.assertEqual(computer.get(url).status_code, 405)
        self.assertRedirects(computer.post(url), LOGIN)
        for browser in (phone, computer):
            self.assertEqual(browser.get(profile).status_code, 302)
        member.refresh_from_db()
        self.assertNotEqual(member.checkin_key(), key)

    def test_names_in_the_middleware_exist(self):
        for name in middleware.OPEN:
            self.assertTrue(reverse(name))


class LoginCodeTests(SafeLoginCase):
    def send(self, email):
        return self.mails(
            lambda: self.client.post(CODE, {"email": email, "step": "send"})
        )

    def code(self):
        return re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]

    def test_member_logs_in_with_a_code(self):
        member = make_member(self.branch).user
        User.objects.filter(pk=member.pk).update(is_email_verified=False)
        page = self.send(member.email.upper())
        self.assertContains(page, "Type the code")
        code = self.code()
        self.assertIn(code, mail.outbox[0].alternatives[0][0])
        self.assertNotIn(code, str(LoginCode.objects.values()))
        data = {"email": member.email, "step": "code", "code": f"{code[:3]} {code[3:]}"}
        response = self.client.post(CODE, {**data, "next": "/faq/"})
        self.assertRedirects(response, "/faq/")
        member.refresh_from_db()
        self.assertTrue(member.is_email_verified)
        self.assertRedirects(
            self.client.get(CODE),
            reverse("accounts:dashboard"),
            fetch_redirect_response=False,
        )
        self.client.logout()
        self.assertContains(self.client.post(CODE, data), "wrong or older")

    def test_code_has_five_tries_and_ten_minutes(self):
        member = make_member(self.branch).user
        self.send(member.email)
        data = {"email": member.email, "step": "code"}
        wrong = {**data, "code": "x"}
        with self.at(minutes=11):
            page = self.client.post(CODE, {**data, "code": self.code()})
            self.assertContains(page, "older than 10 minutes")
        for _ in range(5):
            self.client.post(CODE, wrong)
        page = self.client.post(CODE, {**data, "code": self.code()})
        self.assertContains(page, "wrong or older")
        # A new code, then the limit for the whole day.
        self.send(member.email)
        for _ in range(14):
            self.client.post(CODE, wrong)
        page = self.client.post(CODE, {**data, "code": self.code()})
        self.assertContains(page, "or use your password")
        self.assertContains(self.client.post(CODE, data), "This field is required")

    def test_unknown_address_gets_the_same_answers(self):
        known = make_member(self.branch).user.email
        pages = []
        for email in (known, "nobody@example.com"):
            answers = [self.send(email).content for _ in range(6)]
            data = {"email": email, "step": "code", "code": "000000"}
            answers += [self.client.post(CODE, data).content for _ in range(21)]
            token = rb'csrfmiddlewaretoken" value="[^"]+"|X-CSRFToken": "[^"]+"'
            pages.append(
                [
                    re.sub(token, b"", page).replace(email.encode(), b"")
                    for page in answers
                ]
            )
        self.assertEqual(*pages)
        self.assertIn(b"Too many codes. Wait 60 minutes", pages[0][5])
        self.assertEqual(len(mail.outbox), 5)

    def test_code_does_not_replace_the_second_step(self):
        user = make_user("ADMIN")
        self.connect(user)
        self.send(user.email)
        data = {"email": user.email, "step": "code", "code": self.code()}
        self.assertRedirects(self.client.post(CODE, data), VERIFY)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_d2_next_never_leads_to_another_site(self):
        member = make_member(self.branch).user
        for bad in ("https://evil.example/", "//evil.example", "javascript:alert(1)"):
            self.send(member.email)
            data = {"email": member.email, "step": "code", "code": self.code()}
            response = self.client.post(CODE, {**data, "next": bad})
            self.assertEqual(response["Location"], reverse("accounts:dashboard"))
            self.client.logout()
            cache.clear()

    def test_page_is_kept_through_the_sign_up(self):
        page = self.client.get(f"{LOGIN}?next=/faq/")
        self.assertContains(page, f"{reverse('accounts:signup')}?next=/faq/")
        self.assertContains(page, f"{CODE}?next=/faq/")
        data = {
            "name": "Meera Joshi",
            "email": "meera@example.com",
            "phone": "9876543210",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "date_of_birth": "1995-04-02",
            "terms": "on",
        }
        for number, (given, kept) in enumerate(
            (("/faq/", "?next=%2Ffaq%2F"), ("//evil.example", ""))
        ):
            new = {**data, "email": f"meera{number}@example.com", "next": given}
            self.mails(
                lambda new=new: self.client.post(reverse("accounts:signup"), new)
            )
            link = re.search(r"http://testserver(/\S+)", mail.outbox[-1].body)[1]
            self.assertRedirects(self.client.get(link), LOGIN + kept)


class StaffTests(SafeLoginCase):
    def setUp(self):
        super().setUp()
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.admin = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.new = {
            "name": "Ravi Kumar",
            "new_password1": "Another#Pass456",
            "new_password2": "Another#Pass456",
        }

    def invite(self, by, **data):
        self.client.force_login(by)
        response = self.mails(
            lambda: self.client.post(INVITE, {"email": "ravi@example.com", **data})
        )
        self.client.logout()
        if response.status_code == 302:
            text = mail.outbox[-1].body
            return re.search(r"http://testserver(/\S+)", text)[1]
        return response

    def test_invitation_from_email_to_dashboard(self):
        link = self.invite(self.manager, role="FRONT_DESK")
        self.assertNotIn(link.split("/")[-2], str(StaffInvite.objects.values()))
        page = self.client.get(link)
        self.assertContains(page, "ravi@example.com")
        weak = {**self.new, "new_password1": "12345", "new_password2": "12345"}
        self.assertContains(self.client.post(link, weak), "too short")
        # What the visitor adds to the form changes nothing.
        response = self.client.post(link, {**self.new, "role": "ADMIN"})
        self.assertRedirects(
            response, reverse("accounts:dashboard"), fetch_redirect_response=False
        )
        user = User.objects.get(email="ravi@example.com")
        self.assertEqual(
            (user.role, user.home_branch, user.first_name, user.is_superuser),
            ("FRONT_DESK", self.branch, "Ravi", False),
        )
        dashboard = reverse("administration:dashboard")
        self.assertEqual(self.client.get(dashboard).status_code, 200)
        # Once only.
        self.assertEqual(self.client.get(link).status_code, 410)
        self.assertEqual(self.client.post(link, self.new).status_code, 410)

    def test_d2_invitation_ends(self):
        link = self.invite(self.manager, role="TRAINER")
        with self.at(days=7, minutes=1):
            self.assertEqual(self.client.get(link).status_code, 410)
        self.assertEqual(self.client.get(link).status_code, 200)
        newer = self.invite(self.manager, role="TRAINER")
        self.assertEqual(self.client.get(link).status_code, 410)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(PEOPLE), "ravi@example.com")
        invite = StaffInvite.objects.get()
        url = reverse("accounts:invite_cancel", args=[invite.pk])
        stranger = make_user("BRANCH_MANAGER", home_branch=make_branch())
        other = self.client_class()
        other.force_login(stranger)
        self.assertEqual(other.post(url).status_code, 404)
        self.assertRedirects(self.client.post(url), PEOPLE)
        self.assertEqual(self.client.get(newer).status_code, 410)
        # Nor from somebody who does not work here any more.
        link = self.invite(self.manager, role="TRAINER")
        self.manager.is_active = False
        self.manager.save()
        self.assertEqual(self.client.get(link).status_code, 410)
        self.assertEqual(self.client.get("/accounts/invite/x/").status_code, 410)

    def test_two_people_open_the_same_invitation(self):
        link = self.invite(self.manager, role="FRONT_DESK")
        with mock.patch.object(StaffInvite, "accept", return_value=False):
            self.assertEqual(self.client.post(link, self.new).status_code, 410)
        self.assertFalse(User.objects.filter(email="ravi@example.com").exists())

    def test_d2_manager_cannot_give_a_higher_role(self):
        for role in ("BRANCH_MANAGER", "ADMIN", "MEMBER"):
            page = self.invite(self.manager, role=role)
            self.assertContains(page, "Select a valid choice")
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(self.manager)
        url = reverse("accounts:staff_state", args=[desk.pk])
        for role in ("BRANCH_MANAGER", "ADMIN", "MEMBER", ""):
            self.client.post(url, {"role": role, "action": "save"})
            desk.refresh_from_db()
            self.assertEqual(desk.role, "FRONT_DESK")
        peer = make_user("BRANCH_MANAGER", home_branch=self.branch)
        far = make_user("FRONT_DESK", home_branch=make_branch())
        for person, status in (
            (self.manager, 403),
            (peer, 403),
            (self.admin, 404),
            (far, 404),
            (make_member(self.branch).user, 404),
        ):
            url = reverse("accounts:staff_state", args=[person.pk])
            for action in ("stop", "reset", "save"):
                data = {"action": action, "role": "FRONT_DESK"}
                self.assertEqual(self.client.post(url, data).status_code, status)

    def test_admin_invites_and_needs_a_branch(self):
        page = self.invite(self.admin, role="FRONT_DESK")
        self.assertContains(page, "Choose the branch where this person works.")
        page = self.invite(self.admin, role="ADMIN", email=self.manager.email)
        self.assertContains(page, "already has an account")
        link = self.invite(self.admin, role="ADMIN")
        self.client.post(link, self.new)
        user = User.objects.get(email="ravi@example.com")
        self.assertTrue(user.is_superuser and user.is_staff)
        # An admin without the data admin cannot give it, nor touch who has it.
        plain = make_user("ADMIN")
        self.client.logout()
        self.client.post(
            self.invite(plain, role="ADMIN", email="tara@example.com"), self.new
        )
        self.assertFalse(User.objects.get(email="tara@example.com").is_superuser)
        self.client.force_login(plain)
        url = reverse("accounts:staff_state", args=[self.admin.pk])
        self.assertEqual(self.client.post(url, {"action": "stop"}).status_code, 403)
        nobody = make_user("BRANCH_MANAGER")
        page = self.invite(nobody, role="TRAINER", email="new@example.com")
        self.assertContains(page, "Your account has no branch")

    def test_change_stop_and_reset(self):
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.connect(desk)
        services.new_recovery_codes(desk)
        theirs = self.client_class()
        theirs.force_login(desk)
        self.client.force_login(self.manager)
        page = self.client.get(PEOPLE)
        self.assertContains(page, "Two-step login on")
        self.assertNotContains(page, self.admin.email)
        url = reverse("accounts:staff_state", args=[desk.pk])
        page = self.client.post(url, {"action": "reset"}, follow=True)
        self.assertContains(page, "can connect a new phone")
        self.assertIsNone(services.two_factor_device(desk))
        self.client.post(url, {"action": "stop"})
        self.client.logout()
        self.assertContains(self.log_in(desk), "Please enter a correct")
        self.client.force_login(self.manager)
        self.client.post(url, {"action": "allow"})
        self.assertEqual(theirs.get(reverse("accounts:profile")).status_code, 302)
        self.client.post(url, {"action": "save", "role": "TRAINER"})
        desk.refresh_from_db()
        self.assertEqual((desk.role, desk.is_active), ("TRAINER", True))
        self.assertEqual(desk.trainer_profile.branch, self.branch)
        # An admin moves a second admin down: the data admin closes too.
        second = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        url = reverse("accounts:staff_state", args=[second.pk])
        page = self.client.post(url, {"role": "FRONT_DESK"}, follow=True)
        self.assertContains(page, "Choose the branch where this person works.")
        far = make_branch()
        self.client.post(url, {"role": "FRONT_DESK", "branch": far.pk})
        second.refresh_from_db()
        self.assertEqual(
            (second.role, second.home_branch, second.is_staff, second.is_superuser),
            ("FRONT_DESK", far, False, False),
        )
        self.assertTrue(
            AuditLog.objects.filter(model_name="User", actor=self.admin).exists()
        )

    def test_who_opens_the_pages(self):
        for user in (
            make_user("FRONT_DESK", home_branch=self.branch),
            make_trainer(self.branch).user,
            make_member(self.branch).user,
        ):
            self.client.force_login(user)
            for url in (PEOPLE, INVITE):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        for url in (PEOPLE, INVITE):
            self.assertEqual(self.client.get(url).status_code, 200)
        # Nobody types a password for another person.
        self.assertEqual(self.client.get("/admin/accounts/user/add/").status_code, 403)


class EmailTemplateTests(SimpleTestCase):
    def test_no_email_is_empty(self):
        """A wrong block name gives an email without a text."""
        for path in (Path(settings.BASE_DIR) / "templates" / "emails").glob("*.html"):
            text = path.read_text(encoding="utf-8")
            if "{% extends" in text:
                blocks = re.findall(r"{% block (\w+) %}", text)
                self.assertEqual(blocks, ["body"], path.name)
