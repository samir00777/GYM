from datetime import time, timedelta
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.billing.models import CreditWallet
from apps.classes import services
from apps.classes.models import (
    ClassSchedule,
    ClassSession,
    ClassType,
    FacilitySlot,
    Studio,
    WaitlistEntry,
)
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
)

LAYOUT = [["A1", "A2"], ["B1", None]]


def make_session(branch=None, hours=48, **fields):
    """A class of one hour that starts some hours from now."""
    branch = branch or make_branch()
    studio, _ = Studio.objects.get_or_create(
        branch=branch, name="Main studio", defaults={"capacity": 3}
    )
    kind, _ = ClassType.objects.get_or_create(
        name="Spin", slug="spin", defaults={"description": "Indoor cycling."}
    )
    starts_at = timezone.now() + timedelta(hours=hours)
    defaults = {
        "class_type": kind,
        "studio": studio,
        "starts_at": starts_at,
        "ends_at": starts_at + timedelta(hours=1),
        "capacity": 3,
    }
    if "trainer" not in fields:
        fields["trainer"] = make_trainer(branch)
    return ClassSession.objects.create(**{**defaults, **fields})


def give_credits(member, amount):
    wallet, _ = CreditWallet.objects.get_or_create(member=member)
    wallet.add(amount, validity_days=30)
    return wallet


class ClassesModelTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.member = self.joined()

    def joined(self, **plan):
        member = make_member(branch=self.branch)
        give_membership(member, make_plan(**plan))
        return member

    def refused(self, session, member=None, **options):
        with self.assertRaises(ValidationError) as caught:
            services.book_class(session, member or self.member, **options)
        return caught.exception.message

    def move(self, session, **delta):
        """Move a class in time, so a booking made before becomes late or past."""
        session.starts_at = timezone.now() + timedelta(**delta)
        session.ends_at = session.starts_at + timedelta(hours=1)
        session.save()

    # Booking

    def test_booking_with_a_membership(self):
        session = make_session(self.branch)
        booking = services.book_class(session, self.member)
        self.assertEqual((booking.status, booking.used_credit), ("BOOKED", False))
        self.assertEqual(session.spots_left(), 2)
        reminder = self.member.user.reminders.get()
        self.assertEqual(reminder.template_key, "class_tomorrow")
        self.assertIn("already booked", self.refused(session))
        services.cancel_booking(booking)
        self.assertFalse(self.member.user.reminders.exists())
        self.assertEqual(session.spots_left(), 3)

    def test_credits_pay_without_a_membership(self):
        guest = make_member(branch=self.branch)
        session = make_session(self.branch)
        self.refused(session, guest)
        wallet = give_credits(guest, 1)
        booking = services.book_class(session, guest)
        wallet.refresh_from_db()
        self.assertTrue(booking.used_credit)
        self.assertEqual(wallet.available(), 0)
        services.cancel_booking(booking)
        wallet.refresh_from_db()
        self.assertEqual(wallet.available(), 1)

    def test_plan_without_classes_needs_a_credit(self):
        member = self.joined(includes_classes=False)
        session = make_session(self.branch)
        self.assertIn("does not include classes", self.refused(session, member))
        give_credits(member, 2)
        self.assertTrue(services.book_class(session, member).used_credit)

    def test_home_plan_does_not_cover_another_branch(self):
        member = self.joined(access_scope="HOME")
        self.refused(make_session(), member)
        online = make_session(is_online=True)
        self.assertTrue(services.book_class(online, member))

    def test_refusals(self):
        self.assertIn(
            "for women only", self.refused(make_session(self.branch, women_only=True))
        )
        self.assertIn("started", self.refused(make_session(self.branch, hours=-0.5)))
        self.assertIn(
            "is cancelled",
            self.refused(make_session(self.branch, hours=50, is_cancelled=True)),
        )
        services.book_class(make_session(self.branch, hours=72), self.member)
        clash = make_session(hours=72.5)
        self.assertIn("at that time", self.refused(clash))

    def test_women_only_class(self):
        self.member.user.gender = "F"
        self.member.user.save()
        session = make_session(self.branch, women_only=True)
        self.assertEqual(services.book_class(session, self.member).status, "BOOKED")

    def test_spots(self):
        session = make_session(self.branch)
        Studio.objects.update(layout=LAYOUT)
        first = services.book_class(session, self.member, "A2")
        self.assertEqual(first.spot_label, "A2")
        other = self.joined()
        self.assertIn("just been taken", self.refused(session, other, spot_label="A2"))
        self.assertIn("not on the map", self.refused(session, other, spot_label="Z9"))
        self.assertEqual(services.book_class(session, other).spot_label, "A1")

    # Waitlist

    def test_waitlist_moves_up(self):
        session = make_session(self.branch, capacity=1)
        booking = services.book_class(session, self.member)
        guest, second = make_member(branch=self.branch), self.joined()
        wallet = give_credits(guest, 1)
        entry = services.book_class(session, guest)
        self.assertIsInstance(entry, WaitlistEntry)
        self.assertEqual(services.book_class(session, second).position, 2)
        self.assertIn("already on the waitlist", self.refused(session, second))
        wallet.spend()  # The guest cannot pay any more, so the next one gets it.
        services.cancel_booking(booking)
        self.assertEqual(session.bookings.get(status="BOOKED").member, second)
        self.assertTrue(
            second.user.notifications.filter(title="You have a spot").exists()
        )
        left = services.with_place(session.waitlist.all())
        self.assertEqual([(item.member, item.place) for item in left], [(guest, 1)])

    # Strikes

    def test_late_cancel_is_a_strike(self):
        session = make_session(self.branch)
        booking = services.book_class(session, self.member)
        self.move(session, hours=1)
        self.assertFalse(session.can_cancel_free())
        services.cancel_booking(booking)
        booking.refresh_from_db()
        self.assertTrue(booking.is_late_cancel)
        self.assertEqual(services.recent_strikes(self.member).count(), 1)

    def test_late_cancel_loses_the_credit(self):
        guest = make_member(branch=self.branch)
        wallet = give_credits(guest, 1)
        session = make_session(self.branch)
        booking = services.book_class(session, guest)
        self.move(session, hours=1)
        services.cancel_booking(booking)
        wallet.refresh_from_db()
        self.assertEqual(wallet.available(), 0)
        self.assertEqual(services.recent_strikes(guest).count(), 0)

    def test_three_strikes_pause_booking(self):
        trainer = make_trainer(self.branch)
        for days in (2, 3, 4):
            session = make_session(self.branch, hours=-24 * days, trainer=trainer)
            session.bookings.create(member=self.member, status="NO_SHOW")
        until = services.blocked_until(self.member)
        self.assertAlmostEqual(
            until, timezone.now() + timedelta(days=5), delta=timedelta(minutes=1)
        )
        self.assertIn("Three missed", self.refused(make_session(self.branch)))
        for booking in self.member.class_bookings.select_related("session"):
            session = booking.session
            session.starts_at -= timedelta(days=6)
            session.save()
        self.assertIsNone(services.blocked_until(self.member))

    def test_started_class_cannot_be_cancelled(self):
        session = make_session(self.branch)
        booking = services.book_class(session, self.member)
        self.move(session, minutes=-5)
        with self.assertRaises(ValidationError):
            services.cancel_booking(booking)

    # The gym's side

    def test_cancelled_class_returns_credits(self):
        guest = make_member(branch=self.branch)
        wallet = give_credits(guest, 1)
        session = make_session(self.branch, capacity=1)
        services.book_class(session, guest)
        services.book_class(session, self.member)
        self.assertEqual(services.cancel_session(session), 1)
        self.assertEqual(services.cancel_session(session), 0)
        wallet.refresh_from_db()
        self.assertEqual(wallet.available(), 1)
        self.assertFalse(session.waitlist.exists())
        for person in (guest, self.member):
            self.assertTrue(
                person.user.notifications.filter(title="Class cancelled").exists()
            )

    def test_attendance(self):
        session = make_session(self.branch)
        here = services.book_class(session, self.member)
        missing = services.book_class(session, self.joined())
        with self.assertRaises(ValidationError):
            services.save_attendance(session, {here.pk})
        self.move(session, minutes=-10)
        self.assertEqual(services.save_attendance(session, {here.pk}), 1)
        here.refresh_from_db()
        missing.refresh_from_db()
        self.assertEqual((here.status, missing.status), ("ATTENDED", "NO_SHOW"))

    def test_schedule_command(self):
        soon = timezone.localtime() + timedelta(days=1)
        make_session(self.branch)
        schedule = ClassSchedule.objects.create(
            class_type=ClassType.objects.get(),
            studio=Studio.objects.get(),
            trainer=make_trainer(self.branch),
            weekday=soon.weekday(),
            start_time=time(6, 30),
        )
        came, missed = self.member, self.joined()
        past = make_session(self.branch, hours=-4)
        for member in (came, missed):
            past.bookings.create(member=member)
        came.checkins.create(
            branch=self.branch,
            method="QR",
            checked_in_at=past.starts_at - timedelta(minutes=10),
        )
        before = ClassSession.objects.count()
        for _ in range(2):
            call_command("generate_class_sessions", stdout=StringIO())
        self.assertEqual(ClassSession.objects.count(), before + 2)
        self.assertEqual(past.bookings.get(member=came).status, "ATTENDED")
        self.assertEqual(past.bookings.get(member=missed).status, "NO_SHOW")
        schedule.is_active = False
        self.assertEqual(schedule.generate_sessions(30), 0)

    # Facilities and videos

    def test_facility_rules(self):
        slot = FacilitySlot.objects.create(
            branch=self.branch,
            facility_type="SAUNA",
            starts_at=timezone.now() + timedelta(hours=3),
        )
        same_time = FacilitySlot.objects.create(
            branch=self.branch, facility_type="STEAM", starts_at=slot.starts_at
        )
        booking = services.book_facility(slot, self.member)
        for wrong, member in (
            (slot, self.member),
            (same_time, self.member),
            (slot, self.joined()),
            (same_time, make_member(branch=self.branch)),
        ):
            with self.assertRaises(ValidationError):
                services.book_facility(wrong, member)
        services.cancel_facility_booking(booking)
        self.assertEqual(slot.spots_left(), 1)
        FacilitySlot.objects.update(starts_at=timezone.now() - timedelta(minutes=1))
        slot.refresh_from_db()
        with self.assertRaises(ValidationError):
            services.book_facility(slot, self.member)

    def test_embed_url(self):
        youtube = "https://www.youtube-nocookie.com/embed/abc-1_2"
        for url, player in (
            ("https://www.youtube.com/watch?v=abc-1_2&t=5", youtube),
            ("https://youtu.be/abc-1_2", youtube),
            ("https://youtube.com/shorts/abc-1_2", youtube),
            ("https://vimeo.com/12345", "https://player.vimeo.com/video/12345"),
            ("https://vimeo.com/about", ""),
            ("https://evil.example/watch?v=abc", ""),
            ("https://youtube.com/watch", ""),
        ):
            with self.subTest(url=url):
                self.assertEqual(services.embed_url(url), player)
