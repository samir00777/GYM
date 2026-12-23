"""Health rules at their limits: dates, high blood pressure, strong pain, access."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.assessments.forms import (
    FitnessAssessmentForm,
    RehabExerciseForm,
    RehabExerciseFormSet,
    check_not_future,
)
from apps.assessments.models import PostureAssessment
from apps.assessments.services import (
    can_clear_injury,
    clear_injury,
    members_visible_to,
)
from apps.core.testing import form_error, make_member, make_trainer, make_user
from apps.exercises.models import Exercise

from .test_models import make_muscles


class AssessmentRuleTests(TestCase):
    def setUp(self):
        self.member, self.trainer = make_member(), make_trainer()
        self.trainer.client_assignments.create(member=self.member)
        self.muscles = make_muscles()
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def test_no_dates_in_the_future(self):
        with self.assertRaisesMessage(ValidationError, "cannot be in the future"):
            check_not_future(self.tomorrow)
        form = FitnessAssessmentForm({"date": self.tomorrow}, trainer=self.trainer)
        self.assertIn("in the future", form_error(form, "date"))

    def test_rehab_plan_sets_and_doubles(self):
        form = RehabExerciseForm({"sets": 40})
        self.assertTrue(form_error(form, "sets"))
        bridge = Exercise.objects.create(
            name="Bridge", slug="bridge", primary_muscle=self.muscles["glutes"]
        )

        def errors(sets):
            data = {"exercises-TOTAL_FORMS": 2, "exercises-INITIAL_FORMS": 0}
            for number in range(2):
                data[f"exercises-{number}-exercise"] = bridge.pk
                data[f"exercises-{number}-sets"] = sets
                data[f"exercises-{number}-reps"] = "10"
                data[f"exercises-{number}-times_per_week"] = 3
            formset = RehabExerciseFormSet(data, trainer=self.trainer)
            formset.is_valid()
            return str(formset.non_form_errors()), formset.errors

        self.assertIn("in the plan twice", errors(3)[0])
        self.assertTrue(errors(99)[1][0]["sets"])

    def test_marked_posture(self):
        check = PostureAssessment(member=self.member)
        check.issues = lambda: [{"level": "mild"}, {"level": "marked"}]
        self.assertEqual(check.severity(), "Marked")

    def test_access(self):
        self.assertFalse(members_visible_to(make_user("FRONT_DESK")).exists())
        injury = self.member.injuries.create(
            muscle_group=self.muscles["chest"], pain_level=3
        )
        self.assertTrue(can_clear_injury(self.trainer.user, injury))
        clear_injury(injury, self.trainer.user)
        self.assertFalse(can_clear_injury(self.trainer.user, injury))

    def test_strong_pain_leads_to_a_doctor_and_back_to_the_plan(self):
        injury = self.member.injuries.create(
            muscle_group=self.muscles["quads"], pain_level=3
        )
        plan = injury.rehab_plans.create(
            member=self.member, created_by=self.trainer.user
        )
        self.client.force_login(self.member.user)
        url = reverse("assessments:pain_checkin", args=[injury.pk])
        answer = self.client.post(url, {"pain_level": 8, "notes": ""}, follow=True)
        self.assertRedirects(
            answer, reverse("assessments:rehab_detail", args=[plan.pk])
        )
        self.assertContains(answer, "needs a doctor or physiotherapist")

    def test_high_blood_pressure_is_flagged(self):
        self.client.force_login(self.trainer.user)
        url = reverse("assessments:fitness_create")
        page = self.client.get(url)
        data = {
            name: {"date": timezone.localdate(), "member": self.member.pk}.get(name, 20)
            for name in page.context["form"].fields
        }
        data |= {"resting_hr": 70, "blood_pressure": "150/95", "notes": "Fine"}
        answer = self.client.post(url, data, follow=True)
        self.assertContains(answer, "This blood pressure is high.")
