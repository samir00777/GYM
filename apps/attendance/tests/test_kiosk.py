"""B4: the tablet at the entrance has no user account. Codes for the door change."""

from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.administration.models import AuditLog
from apps.attendance import services
from apps.attendance.models import CheckIn, KioskDevice, KioskPairingCode
from apps.classes.models import ClassBooking
from apps.classes.tests.test_models import make_session
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)
from apps.enquiries.models import Enquiry, TrialPass
from apps.members.services import anonymise_member

COOKIE = "gainz_kiosk"


class KioskCase(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member()
        self.member.user.first_name, self.member.user.last_name = "Asha", "Verma"
        self.member.user.save()
        self.branch = self.member.branch
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.device = KioskDevice.objects.create(branch=self.branch, name="Door")
        self.kiosk = reverse("attendance:kiosk")
        self.pair = reverse("attendance:kiosk_pair")
        self.devices = reverse("attendance:kiosk_devices")

    def connect(self, device=None):
        code = services.create_pairing_code(device or self.device)
        return self.client.post(self.pair, {"code": code})

    def scan(self, token):
        return self.client.post(
            self.kiosk, {"token": token}, headers={"HX-Request": "true"}
        )

    def refused(self, text):
        return self.assertRaisesMessage(ValidationError, text)


class KioskDeviceTests(KioskCase):
    def test_from_the_code_to_the_first_visit(self):
        self.client.force_login(self.manager)
        page = self.client.post(self.devices, {"name": "Tablet", "action": "add"})
        code, device = page.context["code"], KioskDevice.objects.get(name="Tablet")
        self.assertContains(page, code)
        self.assertEqual(
            (device.branch, device.created_by), (self.branch, self.manager)
        )
        self.assertNotIn(code.replace("-", ""), str(KioskPairingCode.objects.values()))

        # On the tablet, where somebody forgot to log out.
        typed = f" {code.lower().replace('-', ' ')} "
        response = self.client.post(self.pair, {"code": typed})
        self.assertRedirects(response, self.kiosk)
        self.assertNotIn("_auth_user_id", self.client.session)
        give_membership(self.member)
        response = self.scan(services.make_checkin_token(self.member))
        self.assertContains(response, "Welcome, Asha")
        self.assertNotContains(response, "Verma")
        self.assertNotContains(response, self.member.member_code)
        visit = CheckIn.objects.get()
        self.assertEqual((visit.branch, visit.method), (self.branch, "QR"))
        response = self.scan(services.make_checkin_token(self.member))
        self.assertContains(response, "Goodbye, Asha")

    def test_b4_kiosk_cookie_opens_no_other_page(self):
        response = self.connect()
        cookie = response.cookies[COOKIE]
        self.assertEqual(cookie["path"], self.kiosk)
        self.assertTrue(cookie["httponly"])
        self.assertNotIn(cookie.value.split(".")[1], self.device.token_hash)
        self.assertEqual(self.client.get(self.kiosk).status_code, 200)
        # The browser would not even send it there. The test does, and it opens nothing.
        for name, args in (
            ("members:list", []),
            ("members:staff_detail", [self.member.pk]),
            ("members:card", [self.member.pk]),
            ("members:dashboard", []),
            ("attendance:scan", []),
            ("attendance:manual", []),
            ("attendance:kiosk_devices", []),
            ("administration:dashboard", []),
            ("administration:revenue", []),
            ("billing:refunds", []),
            ("store:pos", []),
            ("core:contact_inbox", []),
            ("enquiries:pipeline", []),
        ):
            url = reverse(name, args=args)
            response = self.client.get(url)
            self.assertRedirects(
                response,
                f"{reverse('accounts:login')}?next={url}",
                fetch_redirect_response=False,
            )

    def test_blocked_kiosk_stops_at_the_next_request(self):
        self.connect()
        ping = reverse("attendance:kiosk_ping")
        self.assertEqual(self.client.get(ping).status_code, 204)
        self.device.refresh_from_db()
        self.assertTrue(self.device.is_online())
        self.device.block()
        for response in (
            self.scan(services.make_checkin_token(self.member)),
            self.client.get(ping, headers={"HX-Request": "true"}),
        ):
            self.assertEqual(response["HX-Redirect"], self.pair)
        self.assertRedirects(self.client.get(self.kiosk), self.pair)
        self.assertFalse(CheckIn.objects.exists())

    def test_code_works_once_and_for_ten_minutes(self):
        code = services.create_pairing_code(self.device)
        KioskPairingCode.objects.update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.refused("wrong or older"):
            services.pair_kiosk(code)
        old, code = (services.create_pairing_code(self.device) for _ in range(2))
        with self.refused("wrong or older"):
            services.pair_kiosk(old)
        _, first = services.pair_kiosk(code)
        with self.refused("wrong or older"):
            services.pair_kiosk(code)
        # A second tablet with the same name replaces the first.
        _, second = services.pair_kiosk(services.create_pairing_code(self.device))
        self.assertIsNone(services.find_kiosk(first))
        self.assertEqual(services.find_kiosk(second), self.device)

    def test_guessing_codes_is_stopped(self):
        for _ in range(10):
            page = self.client.post(self.pair, {"code": "AAAA-AAAA"})
            self.assertContains(page, "wrong or older")
        self.assertContains(self.connect(), "Too many wrong codes")

    def test_broken_cookies(self):
        self.device.new_token()
        for text in ("", "x", f"{self.device.pk}.", f"{self.device.pk}.x", "999.x"):
            self.assertIsNone(services.find_kiosk(text), text)
        self.assertIsNone(services.find_kiosk("9" * 30 + ".x"))
        fresh = KioskDevice.objects.create(branch=self.branch, name="New")
        self.assertFalse(fresh.check_token(""))

    def test_managers_see_and_block_only_their_own_tablets(self):
        far = KioskDevice.objects.create(branch=make_branch(), name="Far away")
        self.client.force_login(self.manager)
        page = self.client.get(self.devices)
        self.assertContains(page, "Door")
        self.assertNotContains(page, "Far away")
        for device in (far.pk, "x", ""):
            data = {"device": device, "action": "block"}
            self.assertEqual(self.client.post(self.devices, data).status_code, 404)
        data = {"device": self.device.pk, "action": "block"}
        page = self.client.post(self.devices, data, follow=True)
        self.assertContains(page, "Door is blocked.")
        self.assertTrue(AuditLog.objects.filter(model_name="KioskDevice").exists())
        page = self.client.post(self.devices, {**data, "action": "code"})
        self.assertContains(page, page.context["code"])
        self.client.force_login(make_user("ADMIN"))
        self.assertContains(self.client.get(self.devices), "Far away")
        self.client.force_login(make_user("BRANCH_MANAGER"))
        page = self.client.post(self.devices, {"name": "Tablet"})
        self.assertContains(page, "Your account has no branch")

    def test_other_roles(self):
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        for person in (desk, self.member.user, make_trainer(self.branch).user):
            self.client.force_login(person)
            self.assertEqual(self.client.get(self.devices).status_code, 403)
        self.assertEqual(self.client.get(self.kiosk).status_code, 403)
        self.client.force_login(desk)  # For a test.
        self.assertEqual(self.client.get(self.kiosk).status_code, 200)
        self.client.logout()
        self.assertRedirects(self.client.get(self.kiosk), self.pair)

    def test_kiosk_tells_the_next_class(self):
        self.connect()
        give_membership(self.member)
        session = make_session(self.branch, hours=0)
        start = timezone.localtime().replace(hour=23, minute=15, second=0)
        type(session).objects.filter(pk=session.pk).update(
            starts_at=start, ends_at=start + timedelta(minutes=30)
        )
        ClassBooking.objects.create(session=session, member=self.member)
        now = start.replace(hour=20)
        with mock.patch("django.utils.timezone.now", return_value=now):
            page = self.scan(services.make_checkin_token(self.member))
        self.assertContains(
            page, f"You are booked for {session.class_type.name} at 11:15 PM."
        )

    def test_trial_visitor_and_refusals(self):
        self.connect()
        lead = Enquiry.objects.create(
            name="Ravi", phone="9876543210", branch=self.branch
        )
        trial = TrialPass.objects.create(
            enquiry=lead, branch=self.branch, valid_on=timezone.localdate()
        )
        self.assertContains(self.scan(trial.code), "Checked in for your free day")
        self.assertContains(self.scan("https://example.com"), "not a GainzFit code")
        self.assertContains(
            self.scan(services.make_checkin_token(self.member)), "Please wait"
        )

    def test_admin_site_only_shows_kiosks(self):
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        url = reverse("admin:attendance_kioskdevice_change", args=[self.device.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {}).status_code, 403)


class ChangingCodeTests(KioskCase):
    def test_d3_code_stops_after_90_seconds(self):
        now = timezone.now()
        token = services.make_checkin_token(self.member, now)
        for seconds in (0, 29):
            later = now + timedelta(seconds=seconds)
            self.assertEqual(
                services.read_checkin_token(token, later), self.member, seconds
            )
        for seconds in (90, 3600, -90):
            with self.refused("too old"):
                services.read_checkin_token(token, now + timedelta(seconds=seconds))

    def test_changed_codes(self):
        other = make_member()
        prefix, member, step, signature = services.make_checkin_token(
            self.member
        ).split(".")
        for text in (
            f"{prefix}.{other.pk}.{step}.{signature}",
            f"{prefix}.{member}.{int(step) + 1}.{signature}",
            f"{prefix}.{member}.{step}.{signature.lower()}",
            f"{prefix}.{member}.{step}",
            f"{prefix}.{member}.x.{signature}",
            f"{prefix}.²{member}.{step}.{signature}",
            f"{prefix}.{'9' * 40}.{step}.{signature}",
            f"{prefix}.{member}.{step}.é",
            prefix + ".",
        ):
            with self.refused("not a GainzFit code"):
                services.read_checkin_token(text)

    def test_new_key_ends_the_old_phone(self):
        token = services.make_checkin_token(self.member)
        self.member.code_version += 1
        self.member.save()
        with self.refused("not a GainzFit code"):
            services.read_checkin_token(token)

    def test_pages_with_the_code(self):
        self.client.force_login(self.member.user)
        for name in (
            "members:checkin_code",
            "members:dashboard",
            "members:profile",
            "attendance:my_attendance",
        ):
            page = self.client.get(reverse(name))
            self.assertContains(page, self.member.checkin_key(), msg_prefix=name)
            self.assertNotContains(page, self.member.qr_token)
        with mock.patch("apps.members.services.generate_qr_svg") as picture:
            picture.return_value = "<svg/>"
            self.client.get(reverse("members:qr"))
        code = picture.call_args.args[0]
        self.assertEqual(services.read_checkin_token(code), self.member)
        self.client.force_login(self.manager)
        page = self.client.get(reverse("members:checkin_code"))
        self.assertEqual(page.status_code, 403)

    def test_printed_card(self):
        give_membership(self.member)
        with self.refused("This card is blocked"):  # Pictures from before this change.
            services.check_in_token(self.member.qr_token, self.branch)
        old = self.member.qr_token
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(desk)
        url = reverse("members:card", args=[self.member.pk])
        self.assertRedirects(
            self.client.get(url), reverse("members:staff_detail", args=[self.member.pk])
        )
        page = self.client.post(url, {"action": "issue"}, follow=True)
        self.assertContains(page, "data:image/svg+xml;base64,")
        self.member.refresh_from_db()
        self.assertNotEqual(self.member.qr_token, old)
        visit = services.check_in_token(self.member.qr_token, self.branch)
        self.assertEqual(visit.member, self.member)
        page = self.client.post(url, {"action": "block"}, follow=True)
        self.assertContains(page, "The card is blocked.")
        with self.refused("This card is blocked"):
            services.check_in_token(self.member.qr_token, self.branch)
        log = AuditLog.objects.filter(model_name="MemberProfile", actor=desk)
        self.assertEqual(
            [entry.changes["card"] for entry in log.order_by("pk")],
            ["issued", "blocked"],
        )
        far = make_user("FRONT_DESK", home_branch=make_branch())
        self.client.force_login(far)
        self.assertEqual(self.client.post(url, {"action": "issue"}).status_code, 404)

    def test_deleted_account_opens_no_door(self):
        give_membership(self.member)
        services.issue_card(self.member)
        token = services.make_checkin_token(self.member)
        card = self.member.qr_token
        anonymise_member(self.member)
        for text in (token, card):
            with self.assertRaises(ValidationError):
                services.check_in_token(text, self.branch)
