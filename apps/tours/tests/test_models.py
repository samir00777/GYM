from datetime import datetime, time, timedelta
from types import SimpleNamespace

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.enquiries.models import Enquiry
from apps.notifications.models import Reminder
from apps.tours import services
from apps.tours.forms import TourFeedbackForm, TourSlotForm
from apps.tours.models import TourBooking, TourSlot


def make_slot(branch=None, *, hours=48, **fields):
    return TourSlot.objects.create(
        branch=branch or make_branch(),
        starts_at=timezone.now() + timedelta(hours=hours),
        **fields,
    )


def make_booking(slot, **fields):
    defaults = {"name": "Asha", "phone": "9876543210", "email": "asha@example.com"}
    return TourBooking.objects.create(slot=slot, **{**defaults, **fields})


class ToursModelTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.slot = make_slot(self.branch, capacity=2)

    def book(self, slot=None, **fields):
        defaults = {"name": "Asha", "phone": "9876543210", "email": "asha@example.com"}
        with self.captureOnCommitCallbacks(execute=True):
            return services.book_tour(slot or self.slot, **{**defaults, **fields})

    # Slots

    def test_places_and_bookable(self):
        self.assertEqual(self.slot.seats_left(), 2)
        make_booking(self.slot, status="CANCELLED")
        make_booking(self.slot)
        self.assertEqual(self.slot.seats_left(), 1)
        self.assertEqual(services.open_slots().get().places_left, 1)
        self.assertTrue(self.slot.is_bookable())
        make_booking(self.slot)
        self.assertFalse(self.slot.is_bookable())
        self.assertFalse(make_slot(hours=-1).is_bookable())
        self.assertFalse(make_slot(is_active=False).is_bookable())

    # Booking

    def test_booking_makes_a_lead_and_mails_a_calendar_file(self):
        booking = self.book(name="D'Arcy", base_url="https://gym.example")
        self.assertEqual(booking.enquiry.status, "TOUR_BOOKED")
        self.assertTrue(booking.reference_code.startswith("TOUR-"))
        message = mail.outbox[0]
        self.assertEqual(message.to, ["asha@example.com"])
        self.assertIn("D'Arcy", message.body)
        self.assertIn(
            f"https://gym.example/tours/booking/{booking.reference_code}/",
            message.body,
        )
        self.assertEqual(message.attachments[0][0], "tour.ics")

    def test_booking_links_an_open_lead(self):
        lead = Enquiry.objects.create(
            name="Asha", phone="9876543210", branch=self.branch
        )
        self.assertEqual(self.book().enquiry, lead)
        lead.refresh_from_db()
        self.assertEqual(lead.status, "TOUR_BOOKED")

    def test_last_place_goes_to_one_person(self):
        slot = make_slot(self.branch, hours=50, capacity=1)
        stale = TourSlot.objects.get(pk=slot.pk)
        self.book(slot)
        with self.assertRaises(ValidationError):
            self.book(stale, phone="9876500000", email="ravi@example.com")
        self.assertEqual(slot.bookings.count(), 1)
        self.assertEqual(Enquiry.objects.count(), 1)

    def test_one_coming_tour_a_person_at_a_branch(self):
        booking = self.book()
        later = make_slot(self.branch, hours=72)
        for slot in (self.slot, later):
            with self.assertRaises(ValidationError):
                self.book(slot, email="ASHA@example.com", phone="9876500000")
        services.cancel_tour(booking)
        self.assertEqual(self.book(later).slot, later)

    # Outcome

    def test_status_rules(self):
        booking = self.book()
        for status in ("COMPLETED", "NO_SHOW", "BOOKED2", ""):
            with self.assertRaises(ValidationError):
                services.set_status(booking, status)
        services.set_status(booking, "CONFIRMED")
        services.set_status(booking, "CANCELLED")
        self.assertEqual(self.slot.seats_left(), 2)
        for status in ("CONFIRMED", "NO_SHOW", "COMPLETED"):
            with self.assertRaises(ValidationError):
                services.set_status(booking, status)

    def test_completed_tour_plans_a_call_and_asks_for_feedback(self):
        lead = Enquiry.objects.create(name="A", phone="9876543210", branch=self.branch)
        booking = make_booking(make_slot(self.branch, hours=-1), enquiry=lead)
        guide = make_user("FRONT_DESK", home_branch=self.branch)
        with self.captureOnCommitCallbacks(execute=True):
            services.set_status(booking, "COMPLETED", guide, "https://gym.example")
        lead.refresh_from_db()
        self.assertEqual(lead.status, "CONTACTED")
        call = lead.follow_ups.get()
        self.assertEqual(call.staff, guide)
        self.assertEqual(
            timezone.localtime(call.next_follow_up_at),
            timezone.make_aware(
                datetime.combine(timezone.localdate() + timedelta(days=1), time(11))
            ),
        )
        self.assertIn("/feedback/", mail.outbox[0].body)
        with self.captureOnCommitCallbacks(execute=True):
            services.set_status(booking, "COMPLETED", guide, "https://gym.example")
        self.assertEqual((lead.follow_ups.count(), len(mail.outbox)), (1, 1))

    # Reminders

    @override_settings(SITE_URL="https://gym.example")
    def test_mail_reminders_go_out_once_each(self):
        booking = self.book()
        mail.outbox.clear()
        self.assertEqual(services.send_tour_reminders(), 0)

        def starts_in(**delta):
            TourSlot.objects.filter(pk=self.slot.pk).update(
                starts_at=timezone.now() + timedelta(**delta)
            )

        with self.captureOnCommitCallbacks(execute=True):
            starts_in(hours=23)
            self.assertEqual(services.send_tour_reminders(), 1)
            self.assertEqual(services.send_tour_reminders(), 0)
            starts_in(hours=1)
            self.assertEqual(services.send_tour_reminders(), 1)
            self.assertEqual(services.send_tour_reminders(), 0)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(
            f"https://gym.example/tours/booking/{booking.reference_code}/",
            mail.outbox[0].body,
        )

    def test_reminder_inside_two_hours_is_one_mail(self):
        make_booking(make_slot(hours=1))
        self.assertEqual(services.send_tour_reminders(), 1)
        self.assertEqual(services.send_tour_reminders(), 0)

    def test_cancelled_and_past_tours_get_no_reminder(self):
        make_booking(make_slot(hours=1), status="CANCELLED")
        make_booking(make_slot(hours=-1))
        self.assertEqual(services.send_tour_reminders(), 0)

    def test_late_booking_is_not_reminded_at_once(self):
        booking = self.book(make_slot(hours=20))
        self.assertEqual(services.send_tour_reminders(), 0)
        self.assertTrue(booking.day_reminder_sent)
        self.assertFalse(booking.hours_reminder_sent)

    def test_people_with_an_account_get_scheduled_reminders(self):
        user = make_member().user
        booking = self.book(email=user.email.upper())
        self.assertEqual(Reminder.objects.filter(user=user, sent=False).count(), 2)
        self.slot.starts_at = timezone.now() + timedelta(hours=1)
        self.slot.save()
        self.assertEqual(services.send_tour_reminders(), 0)
        services.cancel_tour(booking)
        self.assertFalse(Reminder.objects.exists())

    # Calendar file

    def test_ics_is_valid_and_escaped(self):
        self.branch.address = "1, Main Road; near the lake " + "é" * 60
        self.branch.save()
        text = services.build_ics(make_booking(TourSlot.objects.get(pk=self.slot.pk)))
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        lines = text.split("\r\n")
        self.assertLessEqual(max(len(line.encode()) for line in lines), 75)
        unfolded = text.replace("\r\n ", "")
        self.assertIn("1\\, Main Road\\; near the lake " + "é" * 60, unfolded)
        start = self.slot.starts_at.strftime("%Y%m%dT%H%M%S")
        self.assertRegex(unfolded, f"DTSTART:{start}Z")

    def test_picture_links(self):
        self.assertTrue(services.is_image_url("https://a.example/b.JPG?x=1"))
        self.assertFalse(services.is_image_url("https://a.example/jpg"))

    # Forms

    def test_slot_form_rules(self):
        manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        trainer = make_trainer(self.branch).user
        day = timezone.localdate() + timedelta(days=3)
        data = {
            "branch": self.branch.pk,
            "starts_at": f"{day}T10:00",
            "capacity": 4,
            "guide": trainer.pk,
            "repeat_days": 2,
        }

        def form(**changes):
            return TourSlotForm({**data, **changes}, user=manager)

        good = form()
        self.assertTrue(good.is_valid(), good.errors)
        self.assertEqual(
            [moment.date() for moment in good.slot_times()],
            [day + timedelta(days=offset) for offset in range(3)],
        )
        for changes, field in (
            ({"starts_at": "2020-01-01T10:00"}, "starts_at"),
            ({"branch": make_branch().pk}, "branch"),
            ({"guide": make_trainer().user.pk}, "guide"),
            ({"capacity": 0}, "capacity"),
            ({"repeat_days": 31}, "repeat_days"),
        ):
            self.assertIn(field, form(**changes).errors)
        self.branch.is_24x7 = False
        self.branch.opening_hours = {str(n): ["11:00", "21:00"] for n in range(7)}
        self.branch.save()
        self.assertIn("starts_at", form().errors)
        self.assertTrue(form(starts_at=f"{day}T11:00").is_valid())

    def test_feedback_form_limits(self):
        self.assertTrue(TourFeedbackForm({"rating": 5, "likely_to_join": 0}).is_valid())
        for data in (
            {"rating": 6, "likely_to_join": 5},
            {"rating": 3, "likely_to_join": 11},
            {"rating": 3},
        ):
            self.assertFalse(TourFeedbackForm(data).is_valid())

    # Demo data

    def test_demo_data_can_be_loaded_twice(self):
        from apps.enquiries import demo as enquiries_demo
        from apps.tours import demo

        branches = [
            make_branch(latitude="12.971900", longitude="77.641200") for _ in range(6)
        ]
        desk = make_user("FRONT_DESK", home_branch=branches[0])
        ctx = SimpleNamespace(branches=branches, staff={"front_desk": desk})

        def counts():
            enquiries_demo.load(ctx)
            demo.load(ctx)
            return (
                Enquiry.objects.count(),
                TourSlot.objects.count(),
                TourBooking.objects.count(),
            )

        first = counts()
        self.assertEqual(counts(), first)
        self.assertEqual(first[2], 4)
        self.assertEqual(services.send_tour_reminders(), 0)
