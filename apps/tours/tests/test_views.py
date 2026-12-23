from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.forms import form_stamp
from apps.core.models import Branch
from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.tours.models import TourBooking, TourSlot, VirtualTour

from .test_models import make_booking, make_slot


class ToursViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch(name="Andheri West", slug="andheri-west")
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.data = {
            "name": "Asha",
            "phone": "98765 43210",
            "email": "asha@example.com",
            "opened": form_stamp(10),
        }

    def url(self, name, *args):
        return reverse(f"tours:{name}", args=args)

    def post_booking(self, slot, /, **changes):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                self.url("book", slot.pk), {**self.data, "slot": slot.pk, **changes}
            )

    # Calendar

    def test_calendar_without_branches_or_slots(self):
        response = self.client.get(self.url("list"))
        self.assertContains(response, "No tours are planned")
        Branch.objects.all().delete()
        response = self.client.get(self.url("list"))
        self.assertContains(response, "No branch takes tour bookings yet")

    def test_calendar_shows_free_and_full_slots(self):
        free = make_slot(self.branch, capacity=3)
        full = make_slot(self.branch, hours=49, capacity=1)
        make_booking(full)
        make_slot(self.branch, hours=50, is_active=False)
        make_slot(make_branch())
        response = self.client.get(self.url("list"), {"branch": self.branch.slug})
        self.assertEqual(list(response.context["slots"]), [free, full])
        self.assertContains(response, self.url("book", free.pk))
        self.assertNotContains(response, self.url("book", full.pk))
        self.assertContains(response, "3 left")
        self.assertContains(response, "<h1", count=1)

    def test_calendar_moves_by_week_and_names_the_next_free_tour(self):
        slot = make_slot(self.branch, hours=24 * 10)
        response = self.client.get(
            self.url("list"),
            {"branch": self.branch.slug},
            headers={"HX-Request": "true"},
        )
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, "No tours in these seven days")
        self.assertContains(response, self.url("book", slot.pk))
        later = timezone.localdate() + timedelta(days=7)
        response = self.client.get(
            self.url("list"), {"branch": self.branch.slug, "date": later}
        )
        self.assertEqual(list(response.context["slots"]), [slot])
        self.assertContains(response, "Earlier days")
        response = self.client.get(self.url("list"), {"date": "nonsense"})
        self.assertEqual(response.context["days"][0]["date"], timezone.localdate())

    # Booking

    def test_booking_from_form_to_confirmation(self):
        slot = make_slot(self.branch)
        self.assertContains(self.client.get(self.url("book", slot.pk)), "Andheri West")
        response = self.post_booking(slot)
        booking = TourBooking.objects.get()
        page = self.url("confirmation", booking.reference_code)
        self.assertRedirects(response, page, fetch_redirect_response=False)
        self.assertContains(self.client.get(page), "Your tour is booked")
        self.assertNotContains(self.client.get(page), "Your tour is booked")
        self.assertEqual(booking.enquiry.ip_address, "127.0.0.1")
        (letter,) = [m for m in mail.outbox if m.to == [booking.email]]
        self.assertIn(f"http://testserver{page}", letter.body)
        self.assertEqual(letter.attachments[0][0], "tour.ics")

    def test_bad_bookings_save_nothing(self):
        slot, other = make_slot(self.branch), make_slot(self.branch, hours=60)
        for changes in (
            {"phone": "1"},
            {"email": ""},
            {"website": "x"},
            {"slot": other.pk},
        ):
            response = self.post_booking(slot, **changes)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(TourBooking.objects.exists())

    def test_full_tour_cannot_be_booked(self):
        slot = make_slot(self.branch, capacity=1)
        make_booking(slot, phone="9876500000", email="ravi@example.com")
        response = self.client.get(self.url("book", slot.pk), follow=True)
        self.assertContains(response, "full or closed")
        self.assertContains(self.post_booking(slot), "full or closed")
        self.assertEqual(slot.bookings.count(), 1)
        self.assertEqual(self.client.get(self.url("book", 0)).status_code, 404)

    def test_same_person_cannot_hold_two_places(self):
        slot = make_slot(self.branch)
        self.post_booking(slot)
        self.assertContains(self.post_booking(slot), "already have a tour booked")

    def test_trainers_cannot_book_and_staff_book_for_walk_ins(self):
        slot = make_slot(self.branch)
        self.client.force_login(make_trainer(self.branch).user)
        self.assertEqual(self.client.get(self.url("book", slot.pk)).status_code, 403)
        self.client.force_login(self.desk)
        self.post_booking(slot)
        lead = TourBooking.objects.get().enquiry
        self.assertEqual((lead.source, lead.assigned_to), ("WALK_IN", self.desk))

    # The visitor's own pages

    def test_visitor_can_cancel_until_the_tour_starts(self):
        booking = make_booking(make_slot(self.branch))
        page = self.url("confirmation", booking.reference_code)
        response = self.client.post(page, follow=True)
        self.assertContains(response, "Tour cancelled")
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")
        past = make_booking(make_slot(self.branch, hours=-1))
        self.client.post(self.url("confirmation", past.reference_code))
        past.refresh_from_db()
        self.assertEqual(past.status, "BOOKED")
        self.assertEqual(
            self.client.get(self.url("confirmation", "TOUR-0")).status_code, 404
        )

    def test_calendar_file(self):
        booking = make_booking(make_slot(self.branch))
        url = self.url("ics", booking.reference_code)
        response = self.client.get(url)
        self.assertTrue(response["Content-Type"].startswith("text/calendar"))
        self.assertContains(response, booking.reference_code)
        booking.cancel()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_feedback_once_after_the_tour(self):
        booking = make_booking(make_slot(self.branch, hours=-1))
        url = self.url("feedback", booking.reference_code)
        self.assertEqual(self.client.get(url).status_code, 404)
        booking.mark_completed()
        self.assertContains(self.client.get(url), "How was your tour?")
        response = self.client.post(url, {"rating": 5, "likely_to_join": 20})
        self.assertTrue(response.context["form"].errors)
        page = self.url("confirmation", booking.reference_code)
        for _ in range(2):
            response = self.client.post(url, {"rating": 4, "likely_to_join": 8})
            self.assertRedirects(response, page)
        self.assertEqual(booking.feedback.rating, 4)

    def test_virtual_tours(self):
        self.assertContains(
            self.client.get(self.url("virtual")), "no virtual tour here yet"
        )
        for title, link in (
            ("Video", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            ("Photo", "https://img.example/floor.jpg"),
            ("Street", "https://www.google.com/maps/@?api=1&map_action=pano"),
        ):
            VirtualTour.objects.create(branch=self.branch, title=title, media_url=link)
        response = self.client.get(self.url("virtual"))
        self.assertContains(response, "youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertContains(response, 'src="https://img.example/floor.jpg"')
        self.assertContains(response, "Open the 360 view", count=2)

    # Staff pages

    def test_staff_pages_are_for_staff(self):
        booking = make_booking(make_slot(self.branch))
        pages = [self.url("manage"), self.url("slot_create")]
        for page in pages:
            self.assertRedirects(
                self.client.get(page),
                f"{reverse('accounts:login')}?next={page}",
                fetch_redirect_response=False,
            )
        status = self.url("status", booking.pk)
        for user in (make_member().user, make_trainer(self.branch).user):
            self.client.force_login(user)
            for page in pages:
                self.assertEqual(self.client.get(page).status_code, 403)
            response = self.client.post(status, {"status": "CONFIRMED"})
            self.assertEqual(response.status_code, 403)

    def test_manage_page_shows_the_own_branch(self):
        self.client.force_login(self.desk)
        self.assertContains(self.client.get(self.url("manage")), "No tour slots match")
        slot = make_slot(self.branch, capacity=4)
        booking = make_booking(slot)
        make_booking(slot, name="Ravi")
        elsewhere = make_slot(make_branch())
        response = self.client.get(self.url("manage"), {"q": "asha"})
        self.assertEqual(list(response.context["slots"]), [slot])
        self.assertContains(response, booking.reference_code)
        self.assertContains(response, "2 of 4 places left")
        response = self.client.post(self.url("manage"), {"slot": elsewhere.pk})
        self.assertEqual(response.status_code, 404)
        self.client.post(self.url("manage"), {"slot": slot.pk})
        slot.refresh_from_db()
        self.assertFalse(slot.is_active)

    def test_manage_filters_by_time(self):
        self.client.force_login(self.desk)
        make_slot(self.branch)
        waiting = make_slot(self.branch, hours=-2)
        make_booking(waiting)
        done = make_slot(self.branch, hours=-3)
        make_booking(done, status="COMPLETED")
        for when, slots in (("open", [waiting]), ("past", [waiting, done])):
            response = self.client.get(self.url("manage"), {"when": when})
            self.assertEqual(list(response.context["slots"]), slots)

    def test_slots_can_be_added_for_several_days(self):
        self.client.force_login(self.desk)
        self.assertContains(self.client.get(self.url("slot_create")), "Add a tour slot")
        day = timezone.localdate() + timedelta(days=2)
        data = {
            "branch": self.branch.pk,
            "starts_at": f"{day}T10:00",
            "capacity": 4,
            "repeat_days": 6,
        }
        self.assertRedirects(
            self.client.post(self.url("slot_create"), data), self.url("manage")
        )
        self.assertEqual(TourSlot.objects.filter(branch=self.branch).count(), 7)
        response = self.client.post(self.url("slot_create"), data)
        self.assertContains(response, "already has a tour then")

    def test_status_update(self):
        self.client.force_login(self.desk)
        booking = make_booking(make_slot(self.branch))
        url = self.url("status", booking.pk)
        response = self.client.post(
            url, {"status": "COMPLETED"}, headers={"HX-Request": "true"}
        )
        self.assertContains(response, "has not started yet")
        self.assertTemplateNotUsed(response, "base.html")
        response = self.client.post(url, {"status": "CONFIRMED"})
        self.assertRedirects(response, self.url("manage"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CONFIRMED")
        self.assertEqual(self.client.get(url).status_code, 405)
        foreign = make_booking(make_slot(make_branch()))
        response = self.client.post(
            self.url("status", foreign.pk), {"status": "CONFIRMED"}
        )
        self.assertEqual(response.status_code, 404)
