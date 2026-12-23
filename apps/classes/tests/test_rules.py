"""Class rules for unusual moments: late, taken, no credits, staff actions."""

from datetime import timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.classes import services
from apps.classes.forms import BookingForm, ClassFilterForm
from apps.classes.models import (
    ClassSchedule,
    ClassSession,
    FacilitySlot,
    OnDemandVideo,
)
from apps.classes.views import sessions_run_by
from apps.core.testing import (
    form_error,
    give_membership,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)

from .test_models import LAYOUT, give_credits, make_session


class ClassRuleTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.member = make_member(self.branch)
        self.trainer = make_trainer(self.branch)
        self.client.force_login(self.member.user)

    def session(self, **fields):
        return make_session(self.branch, **{"trainer": self.trainer, **fields})

    def refused(self, text):
        return self.assertRaisesMessage(ValidationError, text)

    def url(self, name, *args):
        return reverse(f"classes:{name}", args=args)

    def test_filters(self):
        noon = timezone.localtime().replace(hour=13, minute=0) + timedelta(days=1)
        session = self.session(starts_at=noon, ends_at=noon + timedelta(hours=1))
        good = {
            "class_type": session.class_type.pk,
            "trainer": self.trainer.pk,
            "time": "afternoon",
        }
        everything = ClassSession.objects.all()
        found = ClassFilterForm(good).filter_queryset(everything)
        self.assertEqual(list(found), [session])
        for change in ({"time": "morning"}, {"trainer": make_trainer().pk}):
            found = ClassFilterForm({**good, **change}).filter_queryset(everything)
            self.assertFalse(found.exists(), change)
        video = OnDemandVideo.objects.create(
            title="Ride", class_type=session.class_type, duration_minutes=20
        )
        page = self.client.get(
            self.url("videos"), {"class_type": session.class_type.pk, "length": 30}
        )
        self.assertContains(page, video.title)

    def test_taken_spot_is_refused(self):
        session = self.session()
        session.studio.layout = LAYOUT
        session.studio.save()
        give_membership(self.member)
        services.book_class(session, self.member, "A1")
        form = BookingForm({"spot_label": "A1"}, session=session)
        self.assertIn("is taken", form_error(form, "spot_label"))

    def test_two_people_press_book_at_the_same_moment(self):
        give_membership(self.member)
        with (
            mock.patch(
                "apps.classes.services.ClassBooking.objects.create",
                side_effect=IntegrityError,
            ),
            self.refused("Somebody was faster"),
        ):
            services.book_class(self.session(), self.member)

    def test_credits_that_run_out_meanwhile(self):
        give_credits(self.member, 1)
        spend = "apps.billing.models.CreditWallet.spend"
        with mock.patch(spend, return_value=False):
            with self.refused("no class credits left"):
                services.book_class(self.session(), self.member)
            session = self.session(hours=60, capacity=1)
            session.waitlist.create(member=self.member, position=1)
            self.assertEqual(services.promote_waitlist(session), [])

    def test_waitlisted_member_can_take_a_free_spot(self):
        give_membership(self.member)
        session = self.session(capacity=1)
        session.waitlist.create(member=self.member, position=1)
        booking = services.book_class(session, self.member)
        self.assertEqual((booking.status, session.waitlist.count()), ("BOOKED", 0))

    def test_late_cancellations_say_what_they_cost(self):
        give_membership(self.member)
        by_plan = services.book_class(self.session(hours=1), self.member)
        url = self.url("cancel", by_plan.pk)
        self.assertContains(self.client.post(url, follow=True), "counts as a strike")
        self.assertContains(
            self.client.post(url, follow=True), "cannot be cancelled any more"
        )
        other = make_member(self.branch)
        give_credits(other, 2)
        by_credit = services.book_class(self.session(hours=1), other)
        self.client.force_login(other.user)
        answer = self.client.post(self.url("cancel", by_credit.pk), follow=True)
        self.assertContains(answer, "the credit is used up")

    def test_book_address_opened_by_hand_shows_the_class(self):
        session = self.session()
        answer = self.client.get(self.url("book", session.pk))
        self.assertRedirects(answer, self.url("session_detail", session.pk))

    def test_recovery_slot_problems_are_shown(self):
        slot = FacilitySlot.objects.create(
            branch=self.branch,
            facility_type="SAUNA",
            starts_at=timezone.now() + timedelta(hours=5),
            capacity=2,
        )
        give_membership(self.member)
        booking = services.book_facility(slot, self.member)
        FacilitySlot.objects.filter(pk=slot.pk).update(starts_at=timezone.now())
        url = self.url("facilities")
        answer = self.client.post(url, {"cancel": booking.pk}, follow=True)
        self.assertContains(answer, "This slot has already started.")
        FacilitySlot.objects.filter(pk=slot.pk).update(
            starts_at=timezone.now() + timedelta(hours=5)
        )
        services.cancel_facility_booking(booking)
        with mock.patch(
            "apps.classes.services.book_facility",
            side_effect=ValidationError("This slot is full."),
        ):
            answer = self.client.post(url, {"slot": slot.pk})
        self.assertContains(answer, "This slot is full.")

    def test_rosters_by_role(self):
        session = self.session()
        self.assertIn(session, sessions_run_by(make_user("ADMIN")))
        self.assertFalse(sessions_run_by(make_user("FRONT_DESK")).exists())
        self.client.force_login(self.trainer.user)
        with mock.patch(
            "apps.classes.services.save_attendance",
            side_effect=ValidationError("The class has not started."),
        ):
            url = self.url("roster", session.pk)
            answer = self.client.post(url, {"action": "attendance"}, follow=True)
        self.assertContains(answer, "The class has not started.")

    def test_admin_actions(self):
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        session = self.session()
        give_membership(self.member)
        booking = services.book_class(session, self.member)

        def run(model, action, pk):
            return self.client.post(
                reverse(f"admin:classes_{model}_changelist"),
                {"action": action, "_selected_action": [pk]},
                follow=True,
            )

        answer = run("classsession", "cancel_sessions", session.pk)
        self.assertContains(answer, "1 bookings cancelled.")
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")
        schedule = ClassSchedule.objects.create(
            class_type=session.class_type,
            studio=session.studio,
            trainer=self.trainer,
            weekday=(timezone.localdate() + timedelta(days=1)).weekday(),
            start_time="07:00",
        )
        answer = run("classschedule", "create_sessions", schedule.pk)
        self.assertContains(answer, "2 sessions created.")
        slot = FacilitySlot.objects.create(
            branch=self.branch, facility_type="SAUNA", starts_at=timezone.now()
        )
        for made in (4, 0):
            answer = run("facilityslot", "repeat_weekly", slot.pk)
            self.assertContains(answer, f"{made} slots created.")

    def test_one_free_spot_goes_to_the_first_in_line(self):
        session = self.session(capacity=1)
        people = [self.member, make_member(self.branch)]
        for position, person in enumerate(people, start=1):
            give_membership(person)
            session.waitlist.create(member=person, position=position)
        booked = services.promote_waitlist(session)
        self.assertEqual([booking.member for booking in booked], [self.member])
        self.assertEqual(session.waitlist.get().member, people[1])
