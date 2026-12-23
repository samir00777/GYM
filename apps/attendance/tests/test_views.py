from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.attendance import services
from apps.attendance.models import CheckIn
from apps.core.models import Branch
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)

from .test_models import make_trial, visit


class AttendanceViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member()
        self.branch = self.member.branch
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(self.desk)

    def url(self, name):
        return reverse(f"attendance:{name}")

    def scan(self, token):
        return self.client.post(self.url("qr_checkin"), {"token": token})

    # Access

    def test_pages_need_the_right_role(self):
        pages = [
            ("scan", self.member.user),
            ("qr_checkin", make_trainer().user),
            ("manual", self.member.user),
            ("my_attendance", self.desk),
        ]
        for name, wrong in pages:
            with self.subTest(name=name):
                url = self.url(name)
                self.client.logout()
                self.assertRedirects(
                    self.client.post(url),
                    f"{reverse('accounts:login')}?next={url}",
                    fetch_redirect_response=False,
                )
                self.client.force_login(wrong)
                self.assertEqual(self.client.post(url).status_code, 403)

    # Front desk

    def test_scan_page(self):
        response = self.client.get(self.url("scan"))
        self.assertContains(response, "Start the camera")
        self.assertContains(response, "0 of 10 people inside")
        self.client.force_login(make_user("FRONT_DESK"))
        self.assertContains(self.client.get(self.url("scan")), "has no branch")
        self.assertContains(self.scan("x"), "has no branch")

    def test_scanning(self):
        response = self.scan(services.make_checkin_token(self.member))
        self.assertContains(response, "Not checked in")
        give_membership(self.member)
        response = self.scan(services.make_checkin_token(self.member))
        self.assertContains(response, "Checked in")
        self.assertContains(response, "1 of 10 people inside")
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(
            self.scan(services.make_checkin_token(self.member)), "Checked out"
        )
        self.assertContains(self.scan("nonsense"), "not a GainzFit code")
        self.assertEqual(CheckIn.objects.get().branch, self.branch)
        self.assertEqual(self.client.get(self.url("qr_checkin")).status_code, 405)

    def test_admin_chooses_the_branch(self):
        other = make_branch()
        give_membership(self.member)
        self.client.force_login(make_user("ADMIN"))
        for name in ("scan", "manual", "kiosk"):
            response = self.client.get(self.url(name), {"branch": other.pk})
            self.assertContains(response, other.name)
        self.client.post(
            f"{self.url('manual')}?branch={other.pk}",
            {"member_code": self.member.member_code},
        )
        self.assertEqual(CheckIn.objects.get().branch, other)

    def test_front_desk_cannot_choose_another_branch(self):
        give_membership(self.member)
        self.client.post(
            f"{self.url('manual')}?branch={make_branch().pk}",
            {"member_code": self.member.member_code},
        )
        self.assertEqual(CheckIn.objects.get().branch, self.branch)

    def test_manual_check_in(self):
        url = self.url("manual")
        self.assertContains(self.client.get(url), "Nobody is checked in")
        response = self.client.post(url, {"member_code": "GF-999999"})
        self.assertTrue(response.context["form"].errors)
        code = self.member.member_code
        self.assertContains(
            self.client.post(url, {"member_code": code}), "Not checked in"
        )
        give_membership(self.member)
        response = self.client.post(url, {"member_code": code})
        self.assertContains(response, "Checked in")
        self.assertContains(response, "Check out</button>")
        response = self.client.post(url, {"member_code": code})
        self.assertContains(response, "Nobody is checked in")

    def test_trial_visitor(self):
        trial = make_trial(self.branch)
        url = self.url("manual")
        response = self.client.post(url, {"member_code": trial.code})
        self.assertContains(response, "Asha")
        self.assertContains(self.client.get(url), "trial visit")
        response = self.client.post(url, {"member_code": trial.code})
        self.assertContains(response, "Checked out")

    # Kiosk

    def test_kiosk(self):
        url = self.url("kiosk")
        response = self.client.get(url)
        self.assertContains(response, "Check in or out")
        self.assertNotContains(response, reverse("attendance:manual"))
        give_membership(self.member)
        services.set_pin(self.member, "4821")
        digits = self.member.member_code.removeprefix("GF-")
        data = {"member_code": digits, "pin": "4821"}
        htmx = {"HX-Request": "true"}
        response = self.client.post(url, data, headers=htmx)
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, "Checked in")
        self.assertNotContains(response, "4821")
        self.assertNotContains(response, digits)
        self.assertEqual(CheckIn.objects.get().method, "PIN")
        for _ in range(5):
            response = self.client.post(url, {**data, "pin": "1111"}, headers=htmx)
        self.assertContains(response, "Wait 15 minutes")
        response = self.client.post(url, data, headers=htmx)
        self.assertContains(response, "Wait 15 minutes")

    # Crowd

    def test_crowd_page_is_public(self):
        url = self.url("crowd")
        self.client.logout()
        self.assertContains(self.client.get(url), "0 of 10 people inside")
        visit(self.member, days_ago=7, hour=18)
        services.take_occupancy_snapshot(self.branch)
        response = self.client.get(url, {"branch": self.branch.pk})
        self.assertContains(response, "6 PM")
        self.assertContains(response, "it is usually quietest at")
        day = (timezone.localdate().weekday() + 1) % 7
        response = self.client.get(url, {"branch": self.branch.pk, "day": day})
        self.assertContains(response, "No check-ins on this day")
        response = self.client.get(url, headers={"HX-Request": "true"})
        self.assertTemplateNotUsed(response, "base.html")
        for wrong in ({"branch": "x"}, {"day": "9"}):
            self.assertEqual(self.client.get(url, wrong).status_code, 200)
        self.assertEqual(self.client.get(url, {"branch": 9999}).status_code, 404)

    def test_crowd_page_for_every_role(self):
        for user in (self.member.user, make_trainer().user, self.desk):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url("crowd")).status_code, 200)

    def test_crowd_page_without_branches(self):
        self.client.logout()
        Branch.objects.all().delete()
        self.assertContains(self.client.get(self.url("crowd")), "no branches yet")

    # A member's own page

    def test_my_attendance(self):
        self.client.force_login(self.member.user)
        url = self.url("my_attendance")
        self.assertContains(self.client.get(url), "No visits yet")
        for days_ago in range(1, 14):
            visit(self.member, days_ago)
        visit(make_member(branch=self.branch), 1)
        response = self.client.get(url)
        self.assertEqual(len(response.context["visits"]), 12)
        self.assertEqual(response.context["total"], 13)
        self.assertEqual(response.context["streak"], 13)
        self.assertEqual(len(self.client.get(url, {"page": 2}).context["visits"]), 1)
        CheckIn.objects.create(member=self.member, branch=self.branch, method="QR")
        self.assertContains(self.client.get(url), "Inside</span>")

    def test_setting_a_pin(self):
        self.client.force_login(self.member.user)
        url = self.url("my_attendance")
        for pin, repeat in (
            ("1234", "1234"),
            ("77777", "77777"),
            ("48", "48"),
            ("4821", "4822"),
            ("48a1", "48a1"),
            ("", ""),
        ):
            with self.subTest(pin=pin, repeat=repeat):
                response = self.client.post(url, {"pin": pin, "repeat": repeat})
                self.assertTrue(response.context["pin_form"].errors)
        self.assertRedirects(
            self.client.post(url, {"pin": "4821", "repeat": "4821"}), url
        )
        self.member.refresh_from_db()
        self.assertTrue(self.member.access_pin.check_pin("4821"))
        self.assertContains(self.client.get(url), "Change your PIN")

    def test_open_visit_of_yesterday_is_shown(self):
        self.client.force_login(self.member.user)
        CheckIn.objects.create(
            member=self.member,
            branch=self.branch,
            method="QR",
            checked_in_at=timezone.now() - timedelta(days=1),
        )
        self.assertContains(self.client.get(self.url("my_attendance")), "Inside")
