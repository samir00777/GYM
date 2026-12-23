from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.classes import services
from apps.classes.models import ClassSession, FacilitySlot, OnDemandVideo, Studio
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)

from .test_models import LAYOUT, give_credits, make_session


class ClassesViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.member = make_member(branch=self.branch)
        self.trainer = make_trainer(self.branch)
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(self.member.user)

    def url(self, name, *args):
        return reverse(f"classes:{name}", args=args)

    def session(self, **fields):
        return make_session(self.branch, **{"trainer": self.trainer, **fields})

    # Access

    def test_pages_need_the_right_role(self):
        session = self.session()
        pages = [
            (self.url("book", session.pk), self.desk),
            (self.url("roster", session.pk), self.member.user),
            (self.url("my_bookings"), self.trainer.user),
            (self.url("facilities"), self.trainer.user),
        ]
        for url, wrong in pages:
            with self.subTest(url=url):
                self.client.logout()
                self.assertRedirects(
                    self.client.get(url),
                    f"{reverse('accounts:login')}?next={url}",
                    fetch_redirect_response=False,
                )
                self.client.force_login(wrong)
                self.assertEqual(self.client.get(url).status_code, 403)

    # Timetable

    def test_schedule_is_public(self):
        self.client.logout()
        url = self.url("schedule")
        self.assertContains(self.client.get(url), "No classes match")
        session = self.session()
        week = timezone.localdate(session.starts_at).isoformat()
        response = self.client.get(url, {"week": week})
        self.assertContains(response, "Spin")
        self.assertContains(response, "3 spots left")
        for query in ({"week": "2026-99-99"}, {"week": "x", "branch": "999"}):
            self.assertEqual(self.client.get(url, query).status_code, 200)
        response = self.client.get(
            url, {"week": week, "women_only": "on"}, headers={"HX-Request": "true"}
        )
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, "No classes match")

    def test_same_time_stands_in_the_same_row_on_every_day(self):
        monday = timezone.localtime() + timedelta(days=14)
        monday = monday.replace(hour=7, minute=0, second=0, microsecond=0)
        monday -= timedelta(days=monday.weekday())
        late = ClassSession.objects.get(pk=self.session().pk)
        for days, hour in ((0, 7), (0, 18), (2, 18), (4, 7)):
            starts_at = (monday + timedelta(days=days)).replace(hour=hour)
            late.pk, late.starts_at = None, starts_at
            late.ends_at = starts_at + timedelta(minutes=45)
            late.save(force_insert=True)
        page = self.client.get(self.url("schedule"), {"week": monday.date()})
        self.assertEqual([time.hour for time in page.context["times"]], [7, 18])
        rows = [[slot["row"] for slot in day["slots"]] for day in page.context["days"]]
        self.assertEqual(rows, [[2, 3], [], [3], [], [2], [], []])
        self.assertContains(page, "45 min")

    def test_schedule_for_each_role(self):
        give_membership(self.member)
        session = self.session(capacity=1)
        services.book_class(session, self.member)
        waiting = make_member(branch=self.branch)
        give_membership(waiting)
        services.book_class(session, waiting)
        week = {"week": timezone.localdate(session.starts_at).isoformat()}
        for user, text in (
            (self.member.user, "Booked"),
            (waiting.user, "Waitlist</span>"),
            (self.trainer.user, "Roster</a>"),
            (self.desk, "Roster</a>"),
        ):
            self.client.force_login(user)
            response = self.client.get(self.url("schedule"), week)
            self.assertContains(response, text)
            self.assertContains(response, "Full, waitlist open")

    # One class

    def test_session_page_states(self):
        session = self.session()
        Studio.objects.update(layout=LAYOUT)
        url = self.url("session_detail", session.pk)
        self.assertContains(self.client.get(url), "You cannot book this class")
        give_credits(self.member, 1)
        self.assertContains(self.client.get(url), "This uses 1 class credit")
        give_membership(self.member)
        response = self.client.get(url)
        self.assertContains(response, "Included in your membership")
        self.assertContains(response, 'value="A1"')
        services.book_class(session, self.member, "A1")
        self.assertContains(self.client.get(url), "You are booked, spot A1")
        self.client.logout()
        self.assertContains(self.client.get(url), "Log in to book")
        for user in (self.trainer.user, self.desk):
            self.client.force_login(user)
            self.assertContains(self.client.get(url), "Open the roster")
        ClassSession.objects.update(is_cancelled=True)
        self.assertContains(self.client.get(url), "This class is cancelled")

    def test_stream_link_is_only_for_booked_members(self):
        session = self.session(is_online=True, stream_url="https://live.example.com/x")
        url = self.url("session_detail", session.pk)
        give_membership(self.member)
        self.assertNotContains(self.client.get(url), "live.example.com")
        services.book_class(session, self.member)
        self.assertContains(self.client.get(url), "live.example.com")

    def test_booking_and_cancelling(self):
        session = self.session()
        Studio.objects.update(layout=LAYOUT)
        url = self.url("book", session.pk)
        self.client.post(url)
        self.assertFalse(session.bookings.exists())
        give_membership(self.member)
        response = self.client.post(url, {"spot_label": "Z1"}, follow=True)
        self.assertContains(response, "not on the map")
        self.client.post(url, {"spot_label": "B1"})
        booking = session.bookings.get()
        self.assertEqual(booking.spot_label, "B1")
        response = self.client.get(self.url("my_bookings"))
        self.assertContains(response, "Cancel booking")
        cancel = self.url("cancel", booking.pk)
        self.assertEqual(self.client.get(cancel).status_code, 405)
        self.client.force_login(make_member(branch=self.branch).user)
        self.assertEqual(self.client.post(cancel).status_code, 404)
        self.client.force_login(self.member.user)
        response = self.client.post(cancel, follow=True)
        self.assertContains(response, "Booking cancelled.")
        response = self.client.get(self.url("my_bookings"), {"when": "past"})
        self.assertContains(response, "Cancelled")

    def test_waitlist(self):
        session = self.session(capacity=1)
        other = make_member(branch=self.branch)
        for member in (other, self.member):
            give_membership(member)
        services.book_class(session, other)
        page, url = self.url("session_detail", session.pk), self.url("book", session.pk)
        self.assertContains(self.client.get(page), "Join the waitlist")
        response = self.client.post(url, follow=True)
        self.assertContains(response, "You are number 1 in line")
        self.assertContains(self.client.get(self.url("my_bookings")), "Number 1 in")
        self.client.post(url, {"leave_waitlist": "1"})
        self.assertFalse(session.waitlist.exists())

    def test_my_bookings_without_data(self):
        for query in ({}, {"when": "past"}):
            response = self.client.get(self.url("my_bookings"), query)
            self.assertEqual(response.status_code, 200)
        self.assertContains(self.client.get(self.url("my_bookings")), "0 of 3")

    # Roster

    def test_roster_for_the_trainer(self):
        session = self.session()
        url = self.url("roster", session.pk)
        self.client.force_login(make_trainer(self.branch).user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.trainer.user)
        self.assertContains(self.client.get(url), "Nobody has booked")
        give_membership(self.member)
        booking = services.book_class(session, self.member)
        self.assertContains(self.client.get(url), self.member.member_code)
        self.assertEqual(
            self.client.post(url, {"action": "cancel_class"}).status_code, 404
        )
        start = timezone.now() - timedelta(minutes=5)
        ClassSession.objects.update(starts_at=start, ends_at=start + timedelta(hours=1))
        self.client.post(url, {"action": "attendance", "present": booking.pk})
        booking.refresh_from_db()
        self.assertEqual(booking.status, "ATTENDED")

    def test_roster_for_the_desk(self):
        session = self.session()
        url = self.url("roster", session.pk)
        self.client.force_login(make_user("FRONT_DESK", home_branch=make_branch()))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.desk)
        give_membership(self.member)
        data = {"action": "add", "member": self.member.member_code}
        self.assertContains(self.client.post(url, data, follow=True), "is booked")
        self.client.post(self.url("cancel", session.bookings.get().pk))
        self.assertEqual(session.bookings.get().status, "CANCELLED")
        self.client.post(url, {"action": "cancel_class"})
        session.refresh_from_db()
        self.assertTrue(session.is_cancelled)

    # Videos

    def test_videos(self):
        self.client.logout()
        url = self.url("videos")
        self.assertContains(self.client.get(url), "No videos match")
        free = OnDemandVideo.objects.create(
            title="Morning stretch",
            video_url="https://youtu.be/abcdef",
            duration_minutes=10,
        )
        locked = OnDemandVideo.objects.create(
            title="Hard core",
            video_url="https://youtu.be/secret",
            duration_minutes=40,
            level="ADVANCED",
            equipment="Mat",
            is_premium=True,
        )
        self.assertContains(self.client.get(url), "Hard core")
        query = {"length": "15", "level": "BEGINNER", "no_equipment": "on"}
        response = self.client.get(url, query)
        self.assertContains(response, "Morning stretch")
        self.assertNotContains(response, "Hard core")
        page = self.client.get(self.url("video_detail", free.pk))
        self.assertContains(page, "embed/abcdef")
        page = self.url("video_detail", locked.pk)
        for login in (False, True):
            if login:
                self.client.force_login(self.member.user)
            self.assertNotContains(self.client.get(page), "secret")
        give_membership(self.member)
        self.assertContains(self.client.get(page), "embed/secret")

    # Facilities

    def test_facilities(self):
        url = self.url("facilities")
        self.assertContains(self.client.get(url), "no slots in the next 7 days")
        slot = FacilitySlot.objects.create(
            branch=self.branch,
            facility_type="SAUNA",
            starts_at=timezone.now() + timedelta(hours=5),
        )
        self.assertContains(self.client.get(url), "1 free")
        response = self.client.post(url, {"slot": slot.pk})
        self.assertTrue(response.context["form"].errors)
        give_membership(self.member)
        self.assertRedirects(self.client.post(url, {"slot": slot.pk}), url)
        booking = slot.bookings.get()
        self.assertContains(self.client.get(url), "Cancel slot")
        self.assertContains(self.client.get(self.url("my_bookings")), "Sauna")
        other = make_member(branch=self.branch)
        self.client.force_login(other.user)
        self.assertContains(self.client.get(url), "full</button>")
        self.assertEqual(self.client.post(url, {"cancel": booking.pk}).status_code, 404)
        self.client.force_login(self.member.user)
        self.client.post(url, {"cancel": booking.pk})
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")

    def test_facilities_at_the_desk(self):
        slot = FacilitySlot.objects.create(
            branch=self.branch,
            facility_type="ICE_BATH",
            starts_at=timezone.now() + timedelta(hours=5),
        )
        give_membership(self.member)
        self.client.force_login(self.desk)
        url = self.url("facilities")
        self.assertContains(self.client.get(url), "Member code")
        url = f"{url}?member={self.member.member_code}"
        self.assertContains(self.client.get(url), "Ice bath")
        self.assertRedirects(self.client.post(url, {"slot": slot.pk}), url)
        self.assertEqual(slot.bookings.get().member, self.member)
        self.client.force_login(make_user("FRONT_DESK", home_branch=make_branch()))
        self.assertEqual(self.client.get(url).status_code, 404)
