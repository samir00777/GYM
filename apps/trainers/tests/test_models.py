from datetime import time, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.trainers import services
from apps.trainers.forms import (
    AvailabilityForm,
    CertificationForm,
    TrainerFilterForm,
    TrainerProfileForm,
    TrainerReviewForm,
)
from apps.trainers.models import Specialization, TrainerProfile


def make_pt_session(trainer, member, *, status="COMPLETED", starts_at=None):
    from apps.training.models import PTPackage, PTPurchase, PTSession

    package = PTPackage.objects.create(title="Ten", sessions_count=10, price=5000)
    starts_at = starts_at or timezone.now() - timedelta(days=1)
    return PTSession.objects.create(
        purchase=PTPurchase.objects.create(
            member=member, package=package, trainer=trainer
        ),
        trainer=trainer,
        member=member,
        branch=trainer.branch,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        status=status,
    )


class TrainersModelTests(TestCase):
    def setUp(self):
        self.trainer = make_trainer(languages="English, Hindi", hourly_rate=900)

    def add_hours(self, start, end, weekday=0):
        return self.trainer.availability.create(
            branch=self.trainer.branch,
            weekday=weekday,
            start_time=time(start),
            end_time=time(end),
        )

    def hours_form(self, start, end, weekday=0):
        return AvailabilityForm(
            {
                "weekday": weekday,
                "start_time": start,
                "end_time": end,
                "branch": self.trainer.branch_id,
            },
            trainer=self.trainer,
        )

    def test_trainer_users_get_a_profile_with_a_unique_slug(self):
        first = make_user("TRAINER", first_name="Priya", last_name="Nair")
        second = make_user("TRAINER", first_name="Priya", last_name="Nair")
        self.assertEqual(first.trainer_profile.slug, "priya-nair")
        self.assertEqual(second.trainer_profile.slug, "priya-nair-2")
        self.assertFalse(TrainerProfile.objects.filter(user=make_user()).exists())

    def test_rating_follows_approved_reviews(self):
        good = self.trainer.reviews.create(member=make_member(), rating=5)
        self.trainer.reviews.create(member=make_member(), rating=2)
        self.trainer.refresh_from_db()
        self.assertEqual(self.trainer.rating_avg, Decimal("3.5"))
        good.is_approved = False
        good.save()
        self.trainer.refresh_from_db()
        self.assertEqual((self.trainer.rating_avg, self.trainer.rating_count), (2, 1))
        self.trainer.reviews.all().delete()
        self.trainer.refresh_from_db()
        self.assertEqual(self.trainer.rating_count, 0)

    def test_overlapping_hours_are_refused(self):
        self.add_hours(9, 12)
        self.assertFalse(self.hours_form("11:00", "13:00").is_valid())
        self.assertFalse(self.hours_form("08:00", "13:00").is_valid())
        self.assertTrue(self.hours_form("12:00", "13:00").is_valid())
        self.assertTrue(self.hours_form("11:00", "13:00", weekday=1).is_valid())
        self.assertIn("end_time", self.hours_form("13:00", "13:00").errors)

    def test_week_has_seven_days_in_order(self):
        slot = self.add_hours(9, 12, weekday=2)
        week = services.weekly_availability(self.trainer)
        self.assertEqual([day["name"][:3] for day in week][:3], ["Mon", "Tue", "Wed"])
        self.assertEqual(week[2]["slots"], [slot])
        self.assertEqual(sum(len(day["slots"]) for day in week), 1)

    def test_only_a_completed_session_counts_as_training_together(self):
        member = make_member()
        session = make_pt_session(self.trainer, member, status="CONFIRMED")
        self.assertFalse(services.has_trained_with(member, self.trainer))
        session.complete()
        self.assertTrue(services.has_trained_with(member, self.trainer))

    def test_filters(self):
        yoga = Specialization.objects.create(name="Yoga", slug="yoga")
        self.trainer.specializations.add(yoga)
        other = make_trainer(
            languages="English,Tamil", hourly_rate=1500, gender="F", rating_avg=4.6
        )

        def found(**data):
            form = TrainerFilterForm(data)
            return set(form.filter_queryset(services.public_trainers()))

        self.assertEqual(found(), {self.trainer, other})
        self.assertEqual(found(specialization="yoga"), {self.trainer})
        self.assertEqual(found(branch=other.branch.slug), {other})
        self.assertEqual(found(language="Tamil"), {other})
        self.assertEqual(found(gender="F"), {other})
        self.assertEqual(found(max_price=1000), {self.trainer})
        self.assertEqual(found(rating="4.5"), {other})
        # A value that does not exist is ignored; the other filters still work.
        self.assertEqual(found(branch="nowhere", language="Tamil"), {other})
        self.assertEqual(services.spoken_languages(), ["English", "Hindi", "Tamil"])

    def test_former_trainers_leave_the_directory(self):
        self.trainer.user.is_active = False
        self.trainer.user.save()
        self.assertNotIn(self.trainer, services.public_trainers())

    def test_profile_form_rules(self):
        data = {
            "years_experience": 3,
            "hourly_rate": 700,
            "languages": "Hindi,, Hindi ",
        }
        form = TrainerProfileForm(data, instance=self.trainer)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["languages"], "Hindi")
        for changes, field in (
            ({"hourly_rate": 50000}, "hourly_rate"),
            ({"hourly_rate": -1}, "hourly_rate"),
            ({"languages": " , "}, "languages"),
        ):
            form = TrainerProfileForm({**data, **changes}, instance=self.trainer)
            self.assertIn(field, form.errors)

    def test_certificate_must_be_a_real_document(self):
        data = {"title": "CPT", "issuer": "ACE", "year": 2020}

        def errors(name, content, **changes):
            files = {"document": SimpleUploadedFile(name, content)}
            return CertificationForm({**data, **changes}, files).errors

        self.assertFalse(errors("a.pdf", b"%PDF-1.4 text"))
        self.assertIn("document", errors("a.pdf", b"MZ program"))
        self.assertIn("document", errors("a.exe", b"%PDF-1.4 text"))
        self.assertIn("year", errors("a.pdf", b"%PDF-1.4", year=1900))

    def test_review_form_takes_one_to_five(self):
        self.assertTrue(TrainerReviewForm({"rating": 5}).is_valid())
        for rating in (0, 6, ""):
            self.assertIn("rating", TrainerReviewForm({"rating": rating}).errors)

    def test_packages_are_own_or_shared_and_active(self):
        from apps.training.models import PTPackage

        def package(**fields):
            return PTPackage.objects.create(
                title="Any", sessions_count=5, price=4000, **fields
            )

        shown = {package(), package(trainer=self.trainer)}
        package(is_active=False)
        package(trainer=make_trainer(make_branch()))
        self.assertEqual(set(services.bookable_packages(self.trainer)), shown)
