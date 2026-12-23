from datetime import datetime, time, timedelta
from io import StringIO

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.attendance import services
from apps.attendance.models import CheckIn, OccupancySnapshot
from apps.billing.models import CreditWallet
from apps.billing.services import freeze_membership
from apps.classes.services import book_class
from apps.classes.tests.test_models import make_session
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
)
from apps.enquiries.models import Enquiry, TrialPass
from apps.training.models import PTPackage, PTPurchase, PTSession


def make_trial(branch, **fields):
    lead = Enquiry.objects.create(name="Asha", phone="9000000001", branch=branch)
    defaults = {"valid_on": timezone.localdate()}
    return TrialPass.objects.create(
        enquiry=lead, branch=branch, **{**defaults, **fields}
    )


def visit(member, days_ago=0, hour=10, minutes=60, branch=None):
    """A finished visit on an earlier day."""
    day = timezone.localdate() - timedelta(days=days_ago)
    start = timezone.make_aware(datetime.combine(day, time(hour)))
    return CheckIn.objects.create(
        member=member,
        branch=branch or member.branch,
        method="QR",
        checked_in_at=start,
        checked_out_at=start + timedelta(minutes=minutes),
    )


class AttendanceModelTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member()
        self.branch = self.member.branch

    def refused(self, call, *args):
        with self.assertRaises(ValidationError) as caught:
            call(*args)
        return caught.exception.message

    def enter(self, member=None, branch=None):
        return services.check_in_member(
            member or self.member, branch or self.branch, "QR"
        )

    # Checking in

    def test_second_scan_checks_out(self):
        give_membership(self.member)
        first = self.enter()
        self.assertIsNone(first.checked_out_at)
        self.assertEqual(self.member.streak.current, 1)
        second = self.enter()
        self.assertEqual(second.pk, first.pk)
        self.assertIsNotNone(second.checked_out_at)
        self.assertNotEqual(self.enter().pk, first.pk)

    def test_another_branch_closes_the_open_visit(self):
        give_membership(self.member)
        first, other = self.enter(), make_branch()
        second = self.enter(branch=other)
        first.refresh_from_db()
        self.assertIsNotNone(first.checked_out_at)
        self.assertEqual((second.branch, second.checked_out_at), (other, None))

    def test_refusals_say_why(self):
        self.assertTrue(self.refused(self.enter))
        subscription = give_membership(self.member, make_plan(access_scope="HOME"))
        self.assertTrue(self.refused(self.enter, self.member, make_branch()))
        freeze_membership(subscription, timezone.localdate(), 5)
        self.assertIn("frozen", self.refused(self.enter))
        subscription.status = "ACTIVE"
        subscription.end_date = timezone.localdate() - timedelta(days=1)
        subscription.save()
        self.assertIn("ended", self.refused(self.enter))
        self.assertFalse(CheckIn.objects.exists())

    def test_check_out_works_after_the_membership_ended(self):
        subscription = give_membership(self.member)
        self.enter()
        subscription.delete()
        self.assertIsNotNone(self.enter().checked_out_at)

    def test_booked_class_or_session_opens_the_door(self):
        soon = timezone.localtime() + timedelta(minutes=5)
        if soon.date() != timezone.localdate():
            self.skipTest("Too close to midnight")
        wallet = CreditWallet.objects.create(member=self.member)
        wallet.add(1, validity_days=30)
        book_class(make_session(self.branch, hours=0.05), self.member)
        self.assertTrue(self.enter())
        self.assertTrue(self.refused(self.enter, self.member, make_branch()))

        client = make_member(branch=self.branch)
        trainer = make_trainer(self.branch)
        package = PTPackage.objects.create(title="One", sessions_count=1, price=1)
        PTSession.objects.create(
            purchase=PTPurchase.objects.create(
                member=client, package=package, trainer=trainer
            ),
            trainer=trainer,
            member=client,
            branch=self.branch,
            starts_at=soon,
            ends_at=soon + timedelta(hours=1),
            status="CONFIRMED",
        )
        self.assertTrue(self.enter(client))

    def test_trial_pass(self):
        trial = make_trial(self.branch)
        self.assertIn(
            "is for", self.refused(services.check_in_code, trial.code, make_branch())
        )
        first = services.check_in_token(trial.code, self.branch)
        self.assertEqual((first.method, first.member), ("TRIAL", None))
        trial.enquiry.refresh_from_db()
        self.assertEqual(trial.enquiry.status, "TRIAL")
        second = services.check_in_code(trial.code.lower(), self.branch)
        self.assertEqual(second.pk, first.pk)
        self.assertIn(
            "used already",
            self.refused(services.check_in_code, trial.code, self.branch),
        )
        early = make_trial(
            self.branch, valid_on=timezone.localdate() + timedelta(days=1)
        )
        self.assertIn(
            "not for today",
            self.refused(services.check_in_code, early.code, self.branch),
        )
        self.assertTrue(self.refused(services.check_in_code, "TRIAL-X", self.branch))

    def test_codes(self):
        give_membership(self.member)
        code = self.member.member_code
        digits = str(int(code.removeprefix("GF-")))
        for typed in (code, code.lower(), digits, f"GF {digits}"):
            self.assertEqual(services.find_member(typed), self.member)
        self.assertIsNone(services.find_member("x"))
        by_code = services.check_in_code(digits, self.branch)
        self.assertEqual(by_code.method, "MANUAL")
        by_token = services.check_in_token(
            services.make_checkin_token(self.member), self.branch
        )
        self.assertEqual(by_token.pk, by_code.pk)
        for token in ("", "nothing"):
            self.assertTrue(self.refused(services.check_in_token, token, self.branch))

    # PIN

    def test_five_wrong_pins_lock_the_code(self):
        services.set_pin(self.member, "4821")
        self.assertNotIn("4821", self.member.access_pin.pin_hash)
        code = self.member.member_code
        self.assertEqual(services.member_for_pin(code, "4821"), self.member)
        for _ in range(4):
            self.assertEqual(
                self.refused(services.member_for_pin, code, "0000"),
                services.WRONG_PIN,
            )
        # Other spellings of the code count as the same member.
        digits = code.removeprefix("GF-")
        self.assertIn(
            "15 minutes", self.refused(services.member_for_pin, digits, "0000")
        )
        self.assertIn("15 minutes", self.refused(services.member_for_pin, code, "4821"))
        cache.clear()
        self.assertEqual(services.member_for_pin(code, "4821"), self.member)

    def test_unknown_code_looks_like_a_wrong_pin(self):
        self.assertEqual(
            self.refused(services.member_for_pin, "999999", "1111"),
            services.WRONG_PIN,
        )

    # Crowd

    def test_occupancy(self):
        for count, level in ((0, "green"), (5, "amber"), (8, "amber"), (9, "red")):
            while CheckIn.objects.count() < count:
                CheckIn.objects.create(
                    member=make_member(branch=self.branch),
                    branch=self.branch,
                    method="QR",
                )
            now = services.current_occupancy(self.branch)
            self.assertEqual((now["count"], now["level"]), (count, level))
            self.assertEqual(now["percent"], self.branch.occupancy_percent())

    def test_busy_hours(self):
        today = timezone.localdate()
        for weeks in (1, 2):
            visit(self.member, days_ago=7 * weeks, hour=18)
        visit(self.member, days_ago=7, hour=7)
        visit(self.member, days_ago=70, hour=6)
        rows = services.busy_hours_forecast(self.branch, today.weekday())
        averages = {row["hour"]: row["average"] for row in rows}
        self.assertEqual(len(rows), 24)
        self.assertEqual((averages[18], averages[7], averages[6]), (1, 0.5, 0))
        self.assertNotIn(18, services.best_hours(rows))
        other_day = services.busy_hours_forecast(self.branch, (today.weekday() + 1) % 7)
        self.assertEqual(services.best_hours(other_day), [])

    def test_busy_hours_follow_the_opening_hours(self):
        branch = make_branch(
            is_24x7=False,
            opening_hours={"0": ["06:00", "22:00"], "1": ["06:00", "21:30"]},
        )
        self.assertEqual(services.open_hours(branch, 0), range(6, 22))
        self.assertEqual(services.open_hours(branch, 1), range(6, 22))
        self.assertEqual(services.busy_hours_forecast(branch, 6), [])

    def test_auto_checkout(self):
        now = timezone.now()
        old, fresh = (
            CheckIn.objects.create(
                member=make_member(branch=self.branch),
                branch=self.branch,
                method="QR",
                checked_in_at=now - timedelta(hours=hours),
            )
            for hours in (6, 1)
        )
        call_command("auto_checkout", stdout=StringIO())
        old.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(old.duration_minutes(), 240)
        self.assertIsNone(fresh.checked_out_at)
        self.assertEqual(OccupancySnapshot.objects.get(branch=self.branch).count, 1)

    # A member's own visits

    def test_attendance_streak(self):
        self.assertEqual(services.attendance_streak(self.member), 0)
        for days_ago in (1, 1, 2, 3, 5):
            visit(self.member, days_ago)
        self.assertEqual(services.attendance_streak(self.member), 3)
        visit(self.member)
        self.assertEqual(services.attendance_streak(self.member), 4)

    def test_calendar(self):
        visit(self.member, 1)
        weeks = services.attendance_calendar(self.member, 3)
        days = [day for week in weeks for day in week]
        self.assertEqual(len(days), 21)
        self.assertEqual(days[0]["date"].weekday(), 0)
        self.assertEqual(sum(day["visits"] for day in days), 1)
        self.assertTrue(all(not day["visits"] for day in days if day["is_future"]))
