from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.billing.services import settle_cash
from apps.classes.models import ClassSession, ClassType, Studio
from apps.core.testing import make_member, make_trainer, make_user
from apps.training import services
from apps.training.models import (
    ClientAssignment,
    Message,
    PTPackage,
    PTSession,
    SessionNote,
)


def at(days, hour, minute=0):
    """A moment some days from today."""
    day = timezone.localdate() + timedelta(days=days)
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def open_every_day(trainer, start=time(8), end=time(20)):
    for weekday in range(7):
        trainer.availability.create(
            branch=trainer.branch, weekday=weekday, start_time=start, end_time=end
        )


def make_package(**fields):
    defaults = {"title": "Ten sessions", "sessions_count": 10, "price": 11800}
    return PTPackage.objects.create(**{**defaults, **fields})


def buy(member, trainer, package=None):
    """A paid purchase."""
    purchase = services.buy_package(
        member, package or make_package(), trainer, method="CASH"
    )
    settle_cash(purchase.payment)
    purchase.refresh_from_db()
    return purchase


def run_session(purchase, days_ago=1, hour=10):
    """A confirmed session that has already taken place."""
    starts_at = at(-days_ago, hour)
    return PTSession.objects.create(
        purchase=purchase,
        trainer=purchase.trainer,
        member=purchase.member,
        branch=purchase.trainer.branch,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        status="CONFIRMED",
    )


class TrainingModelTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.trainer = make_trainer(self.member.branch)
        open_every_day(self.trainer)

    # Buying

    def test_paying_starts_the_package(self):
        package = make_package(validity_days=30)
        purchase = services.buy_package(self.member, package, self.trainer)
        self.assertEqual(purchase.payment.amount, 11800)
        self.assertEqual(purchase.payment.gst_amount, 1800)
        self.assertFalse(purchase.is_active())
        self.assertEqual(list(services.trainers_of(self.member)), [])

        settle_cash(purchase.payment)
        purchase.refresh_from_db()
        self.assertTrue(purchase.is_active())
        self.assertEqual(purchase.expires_on, timezone.localdate() + timedelta(days=30))
        self.assertEqual(list(services.trainers_of(self.member)), [self.trainer])
        self.assertEqual(list(services.clients_for(self.trainer.user)), [self.member])
        services.activate_purchase(purchase)
        self.assertEqual(ClientAssignment.objects.count(), 1)

    def test_trainer_must_take_clients(self):
        busy = make_trainer(self.member.branch, is_accepting_clients=False)
        with self.assertRaises(ValidationError):
            services.buy_package(self.member, make_package(), busy)
        with self.assertRaises(ValidationError):
            services.buy_package(
                self.member, make_package(trainer=self.trainer), make_trainer()
            )

    def test_price_per_session(self):
        package = make_package(sessions_count=3, price=Decimal(1000))
        self.assertEqual(package.price_per_session(), Decimal("333.33"))

    # Booking

    def test_slot_needs_working_hours(self):
        hour = timedelta(hours=1)
        for start, free in (
            (at(1, 8), True),
            (at(1, 19), True),
            (at(1, 19, 30), False),
            (at(1, 7), False),
            (at(1, 23, 30), False),
        ):
            with self.subTest(start=start):
                self.assertEqual(
                    services.is_slot_available(self.trainer, start, start + hour), free
                )

    def test_slot_is_blocked_by_sessions_and_classes(self):
        hour = timedelta(hours=1)
        purchase = buy(self.member, self.trainer)
        session = services.book_pt_session(purchase, at(1, 10))
        studio = Studio.objects.create(
            branch=self.trainer.branch, name="Studio", capacity=5
        )
        lesson = ClassSession.objects.create(
            class_type=ClassType.objects.create(name="Yoga", slug="yoga"),
            studio=studio,
            trainer=self.trainer,
            starts_at=at(1, 15),
            ends_at=at(1, 16),
            capacity=5,
        )

        def free(*when):
            start = at(*when)
            return services.is_slot_available(self.trainer, start, start + hour)

        self.assertFalse(free(1, 10, 30))
        self.assertFalse(free(1, 14, 30))
        self.assertTrue(free(1, 11))
        self.assertTrue(free(1, 14))
        slots = services.open_slots(purchase)
        self.assertNotIn(at(1, 10, 30), slots)
        self.assertNotIn(at(1, 15), slots)
        self.assertIn(at(1, 11), slots)
        services.change_session(session, "cancel", self.member.user)
        ClassSession.objects.filter(pk=lesson.pk).update(is_cancelled=True)
        self.assertTrue(free(1, 10, 30))
        self.assertTrue(free(1, 15))

    def test_booking_rules(self):
        purchase = buy(self.member, self.trainer, make_package(sessions_count=1))
        for start in (at(-1, 10), at(1, 6), at(200, 10)):
            with self.subTest(start=start), self.assertRaises(ValidationError):
                services.book_pt_session(purchase, start)
        session = services.book_pt_session(purchase, at(1, 10))
        self.assertEqual(session.status, "REQUESTED")
        self.assertEqual(session.branch, self.trainer.branch)
        self.assertTrue(self.trainer.user.notifications.exists())
        self.assertEqual(services.sessions_to_book(purchase), 0)
        with self.assertRaises(ValidationError):
            services.book_pt_session(purchase, at(1, 12))

    def test_member_cannot_be_in_two_sessions(self):
        other = make_trainer(self.member.branch)
        open_every_day(other)
        services.book_pt_session(buy(self.member, self.trainer), at(1, 10))
        with self.assertRaises(ValidationError):
            services.book_pt_session(buy(self.member, other), at(1, 10, 30))

    # Running sessions

    def test_confirm_plans_reminders_and_cancel_drops_them(self):
        purchase = buy(self.member, self.trainer)
        session = services.book_pt_session(purchase, at(2, 10))
        with self.assertRaises(ValidationError):
            services.change_session(session, "confirm", self.member.user)
        services.change_session(session, "confirm", self.trainer.user)
        reminder = self.member.user.reminders.get(template_key="pt_session_soon")
        self.assertEqual(reminder.send_at, at(2, 8))
        services.send_session_reminders()
        self.assertEqual(self.trainer.user.reminders.count(), 1)
        with self.assertRaises(ValidationError):
            services.change_session(session, "complete", self.trainer.user)
        services.change_session(session, "cancel", self.member.user)
        self.assertFalse(self.member.user.reminders.exists())
        with self.assertRaises(ValidationError):
            services.change_session(session, "confirm", self.trainer.user)

    def test_online_session_needs_a_link(self):
        purchase = buy(self.member, self.trainer, make_package(mode="ONLINE"))
        session = services.book_pt_session(purchase, at(1, 10))
        self.assertIsNone(session.branch)
        with self.assertRaises(ValidationError):
            services.change_session(session, "confirm", self.trainer.user)
        link = "https://meet.example.com/a"
        services.change_session(session, "confirm", self.trainer.user, link)
        session.refresh_from_db()
        self.assertEqual((session.status, session.meeting_link), ("CONFIRMED", link))

    def test_completed_session_uses_the_package_and_earns(self):
        purchase = buy(self.member, self.trainer)
        session = run_session(purchase)
        services.change_session(session, "complete", self.trainer.user)
        purchase.refresh_from_db()
        self.assertEqual(purchase.sessions_left(), 9)
        self.assertFalse(session.complete())
        today = timezone.localdate()
        earned = services.trainer_earnings(
            self.trainer, today - timedelta(days=1), today
        )
        self.assertEqual(earned, Decimal(1000))
        self.assertEqual(services.trainer_earnings(self.trainer, today, today), 0)
        note = SessionNote.objects.create(session=session, summary="Good work")
        self.assertIn("Notes", str(note))

    # Clients and messages

    def test_contacts_are_only_trainer_and_client(self):
        stranger = make_member()
        buy(self.member, self.trainer)
        self.assertEqual(
            list(services.contacts_for(self.member.user)), [self.trainer.user]
        )
        self.assertEqual(
            list(services.contacts_for(self.trainer.user)), [self.member.user]
        )
        for user in (stranger.user, make_user("ADMIN")):
            self.assertFalse(services.contacts_for(user).exists())

    def test_only_the_first_unread_message_notifies(self):
        buy(self.member, self.trainer)
        self.trainer.user.notifications.all().delete()
        for text in ("Hello", "Are you there?"):
            services.send_message(
                self.member.user, self.trainer.user, Message(text=text)
            )
        self.assertEqual(self.trainer.user.notifications.count(), 1)
        contact = services.conversations_for(self.trainer.user).get()
        self.assertEqual((contact.unread, contact.last_text), (2, "Are you there?"))

    def test_managers_see_their_branch(self):
        buy(self.member, self.trainer)
        manager = make_user("BRANCH_MANAGER", home_branch=self.trainer.branch)
        self.assertEqual(services.clients_for(manager).count(), 1)
        self.assertEqual(services.clients_for(make_user("ADMIN")).count(), 1)
        for user in (make_user("BRANCH_MANAGER"), make_user("FRONT_DESK")):
            self.assertFalse(services.clients_for(user).exists())
