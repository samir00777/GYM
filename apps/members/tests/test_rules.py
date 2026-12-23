"""Profile rules at their limits, and account deletion with files and shared records."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.core.testing import (
    form_error,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)
from apps.exercises.models import Exercise, MuscleGroup
from apps.members import services
from apps.members.forms import (
    FitnessGoalForm,
    MemberFilterForm,
    MemberNoteForm,
    MemberProfileForm,
)
from apps.members.models import FitnessGoal, MemberProfile
from apps.training.models import PTSession
from apps.training.tests.test_models import at, buy, run_session

from .test_models import health_answers


class MemberRuleTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.today = timezone.localdate()
        self.client.force_login(self.member.user)

    def test_members_are_twelve_or_older_to_the_day(self):
        """The year alone is not enough: this birthday may still be to come."""
        twelve_today = self.today.replace(year=self.today.year - 12, day=1)
        eleven = twelve_today + timedelta(days=45)
        for born, fine in ((twelve_today, True), (eleven, False), (self.today, False)):
            form = MemberProfileForm({"date_of_birth": born}, instance=self.member)
            self.assertEqual(form_error(form, "date_of_birth") == "", fine, born)

    def test_goal_numbers(self):
        def problems(kind, start, target):
            data = {"goal_type": kind, "start_value": start, "target_value": target}
            data["target_date"] = self.today + timedelta(days=30)
            return str(FitnessGoalForm(data).errors)

        self.assertIn("0 or more", problems("WEIGHT", -5, 60))
        self.assertIn("between 25 and 350", problems("WEIGHT", 80, 5))
        self.assertIn("required", problems("WEIGHT", 80, ""))
        same = FitnessGoal(start_value=Decimal(5), target_value=Decimal(5))
        self.assertEqual(same.progress_percent(), 100)

    def test_note_needs_words(self):
        self.assertIn("few words", form_error(MemberNoteForm({"note": " a "}), "note"))

    def test_admin_filters_members_by_branch(self):
        other = make_member(make_branch())
        form = MemberFilterForm({"branch": other.branch.pk}, user=make_user("ADMIN"))
        self.assertTrue(form.is_valid())
        members = services.with_staff_columns(MemberProfile.objects.all())
        self.assertEqual(list(form.filter_queryset(members)), [other])

    def test_unknown_goal_action_and_a_clean_declaration(self):
        goal = self.member.goals.create(
            goal_type="WEIGHT",
            start_value=80,
            target_value=70,
            unit="kg",
            target_date=self.today,
        )
        data = {"goal": goal.pk, "action": "dance"}
        answer = self.client.post(reverse("members:profile"), data, follow=True)
        self.assertContains(answer, "Choose what to do with the goal.")
        data = health_answers(signed_name=self.member.user.get_full_name())
        answer = self.client.post(reverse("members:health"), data, follow=True)
        self.assertContains(answer, "Health declaration signed.")

    def test_program_that_ends_today_has_no_next_day(self):
        from apps.programs.models import Program

        program = Program.objects.create(
            title="Short", slug="short", days_per_week=3, duration_weeks=1
        )
        enrollment = self.member.enrollments.create(
            program=program, start_date=self.today - timedelta(days=6)
        )
        self.assertIsNone(services.next_training_date(enrollment))

    def test_deleting_an_account_removes_files_and_keeps_shared_exercises(self):
        storage = InMemoryStorage()
        field = User._meta.get_field("avatar")
        with mock.patch.object(field, "storage", storage):
            user = self.member.user
            user.avatar.save("me.png", ContentFile(b"picture"))
            name = user.avatar.name
            muscle = MuscleGroup.objects.create(name="Arms", slug="arms")
            shared, alone = (
                Exercise.objects.create(
                    name=title,
                    slug=title.lower(),
                    primary_muscle=muscle,
                    is_custom=True,
                    created_by=user,
                )
                for title in ("Shared", "Alone")
            )
            friend = make_member().workout_sessions.create(title="Arms")
            friend.sets.create(exercise=shared, set_number=1, reps=5)
            session = run_session(buy(self.member, make_trainer(self.member.branch)))
            PTSession.objects.filter(pk=session.pk).update(
                starts_at=at(3, 10), ends_at=at(3, 11)
            )
            with self.captureOnCommitCallbacks(execute=True):
                services.anonymise_member(self.member)
            self.assertFalse(storage.exists(name))
        session.refresh_from_db()
        self.assertEqual(session.status, "CANCELLED")
        self.assertTrue(Exercise.objects.filter(pk=shared.pk).exists())
        self.assertFalse(Exercise.objects.filter(pk=alone.pk).exists())

    def test_deleting_rows_removes_their_private_pictures(self):
        from apps.progress.models import ProgressPhoto

        storage = InMemoryStorage()
        with mock.patch.object(
            ProgressPhoto._meta.get_field("image"), "storage", storage
        ):
            photo = ProgressPhoto(member=self.member, date=self.today)
            photo.image.save("front.png", ContentFile(b"picture"))
            with self.captureOnCommitCallbacks(execute=True):
                services._delete_rows(self.member.progress_photos.all())
            self.assertFalse(storage.exists(photo.image.name))
        self.assertFalse(ProgressPhoto.objects.exists())
