from datetime import time, timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.trainers.models import Specialization

from .test_models import make_pt_session

OWN_PAGES = ["dashboard", "profile_edit", "availability"]


class TrainersViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch(name="Koramangala")
        self.trainer = make_trainer(self.branch)
        user = self.trainer.user
        user.first_name, user.last_name = "Priya", "Nair"
        user.save()

    def url(self, name, *args):
        return reverse(f"trainers:{name}", args=args)

    def formset(self, **fields):
        return {
            "years_experience": 5,
            "hourly_rate": 800,
            "languages": "English",
            "certifications-TOTAL_FORMS": 1,
            "certifications-INITIAL_FORMS": 0,
            **fields,
        }

    # Public pages

    def test_directory_is_public_with_and_without_trainers(self):
        response = self.client.get(self.url("list"))
        self.assertContains(response, "Priya Nair")
        self.assertContains(response, "No reviews yet")
        response = self.client.get(self.url("list"), {"max_price": 1, "gender": "O"})
        self.assertContains(response, "No trainer matches")
        self.trainer.user.delete()
        self.assertContains(self.client.get(self.url("list")), "No trainers are listed")

    def test_directory_filters_by_htmx(self):
        yoga = Specialization.objects.create(name="Yoga", slug="yoga")
        other = make_trainer(make_branch())
        other.specializations.add(yoga)
        response = self.client.get(
            self.url("list"), {"specialization": "yoga"}, headers={"HX-Request": "true"}
        )
        self.assertTemplateUsed(response, "trainers/_trainer_cards.html")
        self.assertTemplateNotUsed(response, "base.html")
        self.assertEqual(list(response.context["trainers"]), [other])

    def test_directory_query_count_does_not_grow(self):
        def count():
            with CaptureQueriesContext(connection) as captured:
                self.client.get(self.url("list"))
            return len(captured)

        count()  # The first page load fills the site caches.
        before = count()
        for _ in range(3):
            make_trainer(self.branch)
        self.assertEqual(count(), before)

    def test_empty_profile_page(self):
        response = self.client.get(self.trainer.get_absolute_url())
        self.assertContains(response, "has not written a bio yet")
        self.assertContains(response, "No packages on sale now")
        self.assertContains(response, "No reviews yet")
        self.assertContains(response, "<h1", count=1)
        self.assertEqual(self.client.get(self.url("detail", "nobody")).status_code, 404)

    def test_full_profile_page(self):
        from apps.training.models import PTPackage

        self.trainer.bio = "Teaches yoga."
        self.trainer.intro_video_url = "https://youtu.be/dQw4w9WgXcQ"
        self.trainer.save()
        self.trainer.certifications.create(title="RYT 200", issuer="YA", year=2018)
        self.trainer.availability.create(
            branch=self.branch, weekday=1, start_time=time(9), end_time=time(11)
        )
        PTPackage.objects.create(title="Twelve sessions", sessions_count=12, price=9000)
        self.trainer.reviews.create(member=make_member(), rating=4, comment="Patient")
        self.trainer.reviews.create(
            member=make_member(), rating=1, comment="Hidden text", is_approved=False
        )
        response = self.client.get(self.trainer.get_absolute_url())
        for text in (
            "Teaches yoga.",
            "youtube-nocookie.com/embed/dQw4w9WgXcQ",
            "RYT 200",
            "9:00 a.m. to 11:00 a.m.",
            "Twelve sessions",
            "₹9,000",
            "Patient",
        ):
            self.assertContains(response, text)
        self.assertNotContains(response, "Hidden text")

    # Trainer pages

    def test_own_pages_need_a_trainer(self):
        for name in OWN_PAGES:
            self.assertRedirects(
                self.client.get(self.url(name)),
                f"{reverse('accounts:login')}?next={self.url(name)}",
                fetch_redirect_response=False,
            )
        for user in (make_member().user, make_user("ADMIN")):
            self.client.force_login(user)
            for name in OWN_PAGES:
                self.assertEqual(self.client.get(self.url(name)).status_code, 403)

    def test_dashboard_for_a_new_trainer(self):
        self.client.force_login(make_user("TRAINER"))
        response = self.client.get(self.url("dashboard"))
        self.assertContains(response, "Finish your public profile")
        self.assertContains(response, "No personal training today")
        self.assertContains(response, "₹0")

    def test_dashboard_with_work(self):
        now = timezone.now()
        noon = timezone.localtime().replace(hour=12, minute=0)
        client = make_member(self.branch)
        make_pt_session(self.trainer, client, status="CONFIRMED", starts_at=noon)
        make_pt_session(
            self.trainer, client, status="REQUESTED", starts_at=now + timedelta(days=2)
        )
        make_pt_session(
            make_trainer(), make_member(), status="CONFIRMED", starts_at=noon
        )
        self.trainer.client_assignments.create(member=client)
        self.trainer.coach_checkins.create(
            member=client,
            week_start=timezone.localdate(),
            weight_kg=70,
            energy=3,
            sleep_hours=7,
            adherence=80,
        )
        self.client.force_login(self.trainer.user)
        context = self.client.get(self.url("dashboard")).context
        self.assertEqual(len(context["today_sessions"]), 1)
        self.assertEqual(len(context["requests"]), 1)
        self.assertEqual((context["clients"], context["pending_checkins"]), (1, 1))

    def test_profile_edit_saves_profile_and_certificate(self):
        self.client.force_login(self.trainer.user)
        self.assertContains(self.client.get(self.url("profile_edit")), "Certifications")
        data = self.formset(
            bio="New bio",
            level="MASTER",
            **{
                "certifications-0-title": "CPT",
                "certifications-0-issuer": "ACE",
                "certifications-0-year": 2020,
            },
        )
        response = self.client.post(self.url("profile_edit"), data)
        self.assertRedirects(response, self.url("profile_edit"))
        self.trainer.refresh_from_db()
        self.assertEqual(self.trainer.bio, "New bio")
        self.assertEqual(self.trainer.level, "COACH")
        self.assertEqual(self.trainer.certifications.get().title, "CPT")

    def test_profile_edit_shows_errors_and_saves_nothing(self):
        self.client.force_login(self.trainer.user)
        data = self.formset(bio="X", hourly_rate=99999)
        response = self.client.post(self.url("profile_edit"), data)
        self.assertContains(response, "between ₹0 and ₹20,000")
        self.trainer.refresh_from_db()
        self.assertEqual(self.trainer.bio, "")

    def test_hours_can_be_added_and_removed(self):
        self.client.force_login(self.trainer.user)
        url = self.url("availability")
        self.assertContains(self.client.get(url), "Off", count=7)
        data = {
            "weekday": 0,
            "start_time": "09:00",
            "end_time": "12:00",
            "branch": self.branch.pk,
        }
        self.assertRedirects(self.client.post(url, data), url)
        slot = self.trainer.availability.get()
        self.assertContains(self.client.get(url), "9:00 a.m. to 12:00 p.m.")
        self.assertContains(self.client.post(url, data), "cross this time")
        self.assertEqual(self.trainer.availability.count(), 1)
        self.assertRedirects(self.client.post(url, {"remove": slot.pk}), url)
        self.assertFalse(self.trainer.availability.exists())

    def test_hours_of_another_trainer_are_404(self):
        slot = make_trainer().availability.create(
            branch=self.branch, weekday=1, start_time=time(9), end_time=time(11)
        )
        self.client.force_login(self.trainer.user)
        response = self.client.post(self.url("availability"), {"remove": slot.pk})
        self.assertEqual(response.status_code, 404)

    # Reviews

    def test_review_needs_a_completed_session(self):
        url = self.url("review", self.trainer.slug)
        self.assertRedirects(
            self.client.get(url),
            f"{reverse('accounts:login')}?next={url}",
            fetch_redirect_response=False,
        )
        member = make_member()
        self.client.force_login(member.user)
        self.assertEqual(self.client.get(url).status_code, 403)
        make_pt_session(self.trainer, member)
        self.assertContains(self.client.get(url), "Review Priya Nair")
        self.client.force_login(self.trainer.user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_second_review_replaces_the_first(self):
        member = make_member()
        make_pt_session(self.trainer, member)
        self.client.force_login(member.user)
        url = self.url("review", self.trainer.slug)
        self.assertContains(self.client.post(url, {"rating": 9}), "valid choice")
        for rating in (5, 3):
            response = self.client.post(url, {"rating": rating, "comment": "Clear"})
            self.assertRedirects(response, self.trainer.get_absolute_url() + "#reviews")
        self.trainer.refresh_from_db()
        self.assertEqual((self.trainer.rating_avg, self.trainer.rating_count), (3, 1))
        page = self.client.get(self.trainer.get_absolute_url())
        self.assertContains(page, "Change my review")
