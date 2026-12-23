"""Tour rules for unusual moments: cancelled, missed, no email, another branch."""

from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import form_error, make_branch, make_trainer, make_user
from apps.enquiries.models import Enquiry, FollowUp
from apps.tours import services
from apps.tours.forms import TourFeedbackForm, TourFilterForm, TourSlotForm

from .test_models import make_booking, make_slot


class TourRuleTests(TestCase):
    def setUp(self):
        self.branch = make_branch()

    def test_cancelled_booking_stays_cancelled(self):
        booking = make_booking(make_slot(self.branch))
        self.assertTrue(services.cancel_tour(booking))
        self.assertFalse(services.cancel_tour(booking))
        booking.slot.starts_at = timezone.now()
        for status in ("NO_SHOW", "COMPLETED"):
            with self.assertRaisesMessage(ValidationError, "was cancelled"):
                services.set_status(booking, status)
        done = make_booking(make_slot(self.branch, hours=-2), status="COMPLETED")
        with self.assertRaisesMessage(ValidationError, "Only an open booking"):
            services.set_status(done, "CANCELLED")

    def test_no_show_plans_a_call_for_the_lead(self):
        lead = Enquiry.objects.create(
            name="Asha", phone="9000000001", branch=self.branch
        )
        booking = make_booking(make_slot(self.branch, hours=-2), enquiry=lead)
        services.set_status(booking, "NO_SHOW")
        self.assertEqual(booking.status, "NO_SHOW")
        self.assertIn("Did not come", FollowUp.objects.get(enquiry=lead).notes)
        lead.status = "CONVERTED"
        lead.save()
        other = make_booking(make_slot(self.branch, hours=-3), enquiry=lead)
        services.set_status(other, "NO_SHOW")
        self.assertEqual(FollowUp.objects.count(), 1)

    def test_reminder_without_an_email_address_is_skipped(self):
        make_booking(make_slot(self.branch, hours=1), email="")
        self.assertEqual(services.send_tour_reminders(), 0)

    def test_guide_of_another_branch_is_refused(self):
        guide = make_trainer(make_branch()).user
        soon = timezone.localtime() + timezone.timedelta(days=2)
        data = {
            "branch": self.branch.pk,
            "starts_at": soon.strftime("%Y-%m-%dT%H:%M"),
            "guide": guide.pk,
            "capacity": 3,
        }
        form = TourSlotForm(data, user=make_user("ADMIN"))
        self.assertIn("another branch", form_error(form, "guide"))

    def test_rating_and_dates_are_checked(self):
        form = TourFeedbackForm({"rating": 9})
        self.assertTrue(form_error(form, "rating"))
        form.cleaned_data = {"rating": 9}
        self.assertRaises(ValidationError, form.clean_rating)
        self.assertTrue(TourFilterForm({"date": "2026-12-24"}).is_valid())
        self.assertFalse(TourFilterForm({"date": "9999-12-31"}).is_valid())
        page = self.client.get(reverse("tours:list"), {"date": "9999-12-31"})
        self.assertEqual(page.status_code, 200)

    def test_staff_see_why_a_status_is_refused(self):
        self.client.force_login(make_user("ADMIN"))
        booking = make_booking(make_slot(self.branch))
        url = reverse("tours:status", args=[booking.pk])
        answer = self.client.post(url, {"status": "COMPLETED"}, follow=True)
        self.assertContains(answer, "This tour has not started yet.")

    def test_too_many_bookings_from_one_address(self):
        slot = make_slot(self.branch)
        data = {"slot": slot.pk, "name": "A", "phone": "9876543210", "email": "a@b.in"}
        with mock.patch("apps.enquiries.services.is_rate_limited", return_value=True):
            answer = self.client.post(reverse("tours:book", args=[slot.pk]), data)
        self.assertNotEqual(answer.status_code, 302)
        self.assertFalse(slot.bookings.exists())
