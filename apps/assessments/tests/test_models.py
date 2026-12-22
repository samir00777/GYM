from datetime import timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.assessments.models import (
    FitnessAssessment,
    InjuryRecord,
    PostureAssessment,
    RehabPlan,
)
from apps.assessments.services import (
    analyse_posture_angles,
    clear_injury,
    muscles_to_avoid,
    posture_recommendations,
    record_pain,
    save_posture_check,
)
from apps.core.testing import make_member, make_trainer
from apps.exercises.models import MuscleGroup
from apps.training.models import ClientAssignment


def make_muscles():
    """The muscles the tests use, by slug."""
    rows = {
        "quads": "LOWER",
        "hamstrings": "LOWER",
        "glutes": "LOWER",
        "chest": "UPPER",
        "full-body": "CORE",
    }
    return {
        slug: MuscleGroup.objects.create(
            name=slug.replace("-", " ").capitalize(), slug=slug, body_region=region
        )
        for slug, region in rows.items()
    }


def fake_notify():
    return mock.patch("apps.notifications.services.notify")


class AssessmentsModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = make_member()
        cls.trainer = make_trainer()
        cls.muscles = make_muscles()

    def make_injury(self, slug="quads", **fields):
        defaults = {"member": self.member, "pain_level": 4}
        return InjuryRecord.objects.create(
            muscle_group=self.muscles[slug], **{**defaults, **fields}
        )

    def ids(self, *slugs):
        return {self.muscles[slug].pk for slug in slugs}

    def test_fitness_score_runs_from_0_to_100(self):
        best = FitnessAssessment(
            resting_hr=50, pushups=60, plank_seconds=200, sit_reach_cm=30
        )
        worst = FitnessAssessment(
            resting_hr=110, pushups=0, plank_seconds=0, sit_reach_cm=-20
        )
        self.assertEqual(best.fitness_score(), 100)
        self.assertEqual(worst.fitness_score(), 0)

    def test_muscles_to_avoid_adds_linked_muscles(self):
        self.make_injury("quads")
        self.assertEqual(
            muscles_to_avoid(self.member),
            self.ids("quads", "hamstrings", "glutes", "full-body"),
        )

    def test_healed_injuries_and_other_members_do_not_count(self):
        self.assertEqual(muscles_to_avoid(self.member), set())
        self.make_injury("chest", is_active=False)
        self.make_injury("quads", member=make_member())
        self.assertEqual(muscles_to_avoid(self.member), set())

    def test_posture_levels_and_advice(self):
        findings = analyse_posture_angles(
            {
                "head_forward_deg": 15,
                "shoulder_tilt_deg": -7,
                "pelvic_tilt_deg": 2,
                "knee_valgus_deg": 16,
            }
        )
        self.assertEqual(
            [finding["level"] for finding in findings], ["ok", "mild", "ok", "marked"]
        )
        advice = posture_recommendations(findings)
        self.assertIn("Single-arm rows", advice)
        self.assertIn("clamshells", advice)
        self.assertNotIn("Chin tucks", advice)
        self.assertIn("physiotherapist", advice)

    def test_posture_check_saves_findings_and_severity(self):
        check = save_posture_check(
            PostureAssessment(
                member=self.member,
                head_forward_deg=20,
                shoulder_tilt_deg=1,
                pelvic_tilt_deg=0,
                knee_valgus_deg=0,
            )
        )
        check.refresh_from_db()
        self.assertEqual(check.severity(), "Mild")
        self.assertEqual(
            [issue["label"] for issue in check.issues()], ["Head position"]
        )

    def test_good_posture_has_no_exercises(self):
        findings = analyse_posture_angles(
            dict.fromkeys(
                [
                    "head_forward_deg",
                    "shoulder_tilt_deg",
                    "pelvic_tilt_deg",
                    "knee_valgus_deg",
                ],
                0,
            )
        )
        self.assertIn("Nothing stood out", posture_recommendations(findings))

    def test_rehab_progress_follows_the_calendar(self):
        plan = RehabPlan(weeks=4, start_date=timezone.localdate() - timedelta(days=14))
        self.assertEqual(plan.progress_percent(), 50)
        plan.start_date = timezone.localdate() + timedelta(days=3)
        self.assertEqual(plan.progress_percent(), 0)
        plan.start_date = timezone.localdate() - timedelta(days=90)
        self.assertEqual(plan.progress_percent(), 100)

    def test_only_the_own_trainer_clears_an_injury(self):
        injury = self.make_injury()
        with fake_notify() as notify:
            with self.assertRaises(ValidationError):
                clear_injury(injury, self.trainer.user)
            ClientAssignment.objects.create(trainer=self.trainer, member=self.member)
            with self.assertRaises(ValidationError):
                clear_injury(injury, self.member.user)
            clear_injury(injury, self.trainer.user)
        injury.refresh_from_db()
        self.assertFalse(injury.is_active)
        self.assertEqual(injury.cleared_by, self.trainer.user)
        self.assertEqual(notify.call_args.args[0], self.member.user)

    def test_member_without_a_trainer_clears_it_themselves(self):
        injury = self.make_injury()
        with fake_notify():
            clear_injury(injury, self.member.user)
        self.assertFalse(injury.is_active)

    def test_pain_is_kept_once_a_day_and_rising_pain_tells_the_trainer(self):
        injury = self.make_injury(pain_level=4)
        ClientAssignment.objects.create(trainer=self.trainer, member=self.member)
        with fake_notify() as notify:
            record_pain(injury, 3)
            notify.assert_not_called()
            record_pain(injury, 6, "Worse after stairs")
        self.assertEqual(notify.call_args.args[0], self.trainer.user)
        self.assertEqual(injury.pain_checkins.count(), 1)
        self.assertEqual(injury.pain_checkins.get().pain_level, 6)
