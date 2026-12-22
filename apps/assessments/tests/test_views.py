from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.assessments.models import (
    FitnessAssessment,
    InjuryRecord,
    PainCheckIn,
    PostureAssessment,
    RehabPlan,
)
from apps.assessments.services import save_posture_check
from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.models import Exercise
from apps.training.models import ClientAssignment

from .test_models import make_muscles

ANGLES = {
    "head_forward_deg": "18.5",
    "shoulder_tilt_deg": "-2",
    "pelvic_tilt_deg": "3",
    "knee_valgus_deg": "4",
}


class AssessmentsViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = make_member()
        cls.stranger = make_member()
        cls.trainer = make_trainer()
        ClientAssignment.objects.create(trainer=cls.trainer, member=cls.member)
        cls.muscles = make_muscles()
        cls.exercise = Exercise.objects.create(
            name="Wall sit",
            slug="wall-sit",
            primary_muscle=cls.muscles["quads"],
            instructions="Sit against a wall",
        )

    def make_injury(self, member=None, **fields):
        return InjuryRecord.objects.create(
            member=member or self.member,
            muscle_group=self.muscles["quads"],
            **{"pain_level": 5, **fields},
        )

    def make_check(self, member=None):
        return save_posture_check(
            PostureAssessment(member=member or self.member, **ANGLES)
        )

    def make_plan(self, member=None):
        injury = self.make_injury(member)
        plan = RehabPlan.objects.create(
            member=injury.member, injury=injury, created_by=self.trainer.user
        )
        plan.exercises.create(exercise=self.exercise)
        return plan

    def fitness_data(self, **changes):
        return {
            "member": self.member.pk,
            "date": timezone.localdate().isoformat(),
            "resting_hr": 70,
            "blood_pressure": "120/80",
            "pushups": 20,
            "plank_seconds": 60,
            "sit_reach_cm": 5,
            "notes": "",
            **changes,
        }

    def rehab_data(self, injury, **changes):
        return {
            "injury": injury.pk,
            "start_date": timezone.localdate().isoformat(),
            "weeks": 4,
            "notes": "",
            "exercises-TOTAL_FORMS": 2,
            "exercises-INITIAL_FORMS": 0,
            "exercises-0-exercise": self.exercise.pk,
            "exercises-0-sets": 3,
            "exercises-0-reps": "12",
            "exercises-0-times_per_week": 3,
            "exercises-1-exercise": "",
            "exercises-1-sets": 2,
            "exercises-1-reps": "10",
            "exercises-1-times_per_week": 3,
            **changes,
        }

    def test_pages_need_a_login_and_the_right_role(self):
        pages = [
            reverse("assessments:list"),
            reverse("assessments:posture"),
            reverse("assessments:fitness_create"),
            reverse("assessments:injury_report"),
            reverse("assessments:rehab_create"),
        ]
        for page in pages:
            with self.subTest(page):
                self.client.logout()
                self.assertRedirects(
                    self.client.get(page),
                    f"{reverse('accounts:login')}?next={page}",
                    fetch_redirect_response=False,
                )
                self.client.force_login(make_user("FRONT_DESK"))
                self.assertEqual(self.client.get(page).status_code, 403)

    def test_member_cannot_open_trainer_pages(self):
        self.client.force_login(self.member.user)
        for name in ("fitness_create", "rehab_create"):
            page = reverse(f"assessments:{name}")
            self.assertEqual(self.client.get(page).status_code, 403)
        self.client.force_login(self.trainer.user)
        page = reverse("assessments:injury_report")
        self.assertEqual(self.client.get(page).status_code, 403)

    def test_list_without_data(self):
        for user in (self.member.user, self.trainer.user):
            self.client.force_login(user)
            response = self.client.get(reverse("assessments:list"))
            self.assertContains(response, "No fitness tests yet")
            self.assertContains(response, "No open injuries")

    def test_list_shows_own_records_only(self):
        for member, notes in ((self.member, "mine"), (self.stranger, "not mine")):
            FitnessAssessment.objects.create(
                member=member,
                assessor=self.trainer,
                resting_hr=70,
                blood_pressure="120/80",
                pushups=10,
                plank_seconds=30,
                sit_reach_cm=1,
                notes=notes,
                date=timezone.localdate() - timedelta(days=50),
            )
            self.make_check(member)
            self.make_plan(member)
        for user in (self.member.user, self.trainer.user):
            self.client.force_login(user)
            response = self.client.get(reverse("assessments:list"))
            self.assertEqual(len(response.context["fitness_assessments"]), 1)
            self.assertEqual(len(response.context["postures"]), 1)
            self.assertEqual(len(response.context["open_injuries"]), 1)
            self.assertEqual(len(response.context["rehab_plans"]), 1)
            self.assertNotContains(response, "not mine")
        self.client.force_login(self.member.user)
        response = self.client.get(reverse("assessments:list"))
        self.assertContains(response, "Your next fitness test is due")
        self.assertContains(response, "Hamstrings")

    def test_trainer_saves_a_fitness_test_for_a_client(self):
        self.client.force_login(self.trainer.user)
        page = reverse("assessments:fitness_create")
        self.assertContains(self.client.get(page), str(self.member.user))
        response = self.client.post(page, self.fitness_data(), follow=True)
        self.assertContains(response, "Fitness test saved")
        self.assertEqual(FitnessAssessment.objects.get().assessor, self.trainer)

    def test_fitness_test_refuses_strangers_and_bad_blood_pressure(self):
        self.client.force_login(self.trainer.user)
        page = reverse("assessments:fitness_create")
        response = self.client.post(page, self.fitness_data(member=self.stranger.pk))
        self.assertTrue(response.context["form"].has_error("member"))
        response = self.client.post(page, self.fitness_data(blood_pressure="80/120"))
        self.assertTrue(response.context["form"].has_error("blood_pressure"))
        self.assertFalse(FitnessAssessment.objects.exists())

    def test_very_high_blood_pressure_gives_a_warning(self):
        self.client.force_login(self.trainer.user)
        response = self.client.post(
            reverse("assessments:fitness_create"),
            self.fitness_data(blood_pressure="185/100"),
            follow=True,
        )
        self.assertContains(response, "very high")

    def test_posture_page_asks_for_consent_first(self):
        self.client.force_login(self.member.user)
        response = self.client.get(reverse("assessments:posture"))
        self.assertContains(response, "The video stays on this device")
        self.assertContains(response, "not a diagnosis")
        self.assertContains(response, "data-start disabled")

    def test_member_saves_angles_from_camera_or_by_hand(self):
        self.client.force_login(self.member.user)
        page = reverse("assessments:posture")
        response = self.client.post(page, {**ANGLES, "source": "CAMERA"}, follow=True)
        self.assertContains(response, "18.5&deg;")
        self.client.post(page, ANGLES)
        methods = PostureAssessment.objects.order_by("pk").values_list(
            "method", flat=True
        )
        self.assertEqual(list(methods), ["CAMERA", "MANUAL"])

    def test_posture_refuses_impossible_angles(self):
        self.client.force_login(self.member.user)
        response = self.client.post(
            reverse("assessments:posture"), {**ANGLES, "knee_valgus_deg": "95"}
        )
        self.assertTrue(response.context["form"].has_error("knee_valgus_deg"))

    def test_trainer_checks_posture_of_own_clients_only(self):
        self.client.force_login(self.trainer.user)
        page = reverse("assessments:posture")
        self.client.post(page, {**ANGLES, "member": self.member.pk})
        check = PostureAssessment.objects.get()
        self.assertEqual((check.method, check.assessor), ("TRAINER", self.trainer))
        response = self.client.post(page, {**ANGLES, "member": self.stranger.pk})
        self.assertTrue(response.context["form"].has_error("member"))

    def test_posture_report_is_private(self):
        first, second = self.make_check(), self.make_check()
        page = reverse("assessments:posture_report", args=[second.pk])
        for user, status in (
            (self.member.user, 200),
            (self.trainer.user, 200),
            (self.stranger.user, 404),
            (make_trainer().user, 404),
        ):
            self.client.force_login(user)
            self.assertEqual(self.client.get(page).status_code, status)
        self.client.force_login(self.member.user)
        self.assertEqual(self.client.get(page).context["previous"], first)

    def test_injury_form_works_with_and_without_the_body_map(self):
        self.client.force_login(self.member.user)
        page = reverse("assessments:injury_report")
        with mock.patch(
            "apps.assessments.views.BODY_MAP_TEMPLATE", "exercises/_missing.html"
        ):
            response = self.client.get(page)
        self.assertIsNone(response.context["body_map"])
        self.assertContains(response, 'value="quads"')
        self.assertContains(self.client.get(page), "id_muscle_group")

    def test_member_reports_an_injury_once(self):
        self.client.force_login(self.member.user)
        page = reverse("assessments:injury_report")
        data = {
            "muscle_group": "quads",
            "pain_level": 8,
            "started_on": timezone.localdate().isoformat(),
            "description": "Twisted my knee",
        }
        response = self.client.post(page, data, follow=True)
        self.assertContains(response, "needs a doctor or physiotherapist")
        injury = InjuryRecord.objects.get()
        self.assertEqual(injury.member, self.member)
        response = self.client.post(page, data)
        self.assertTrue(response.context["form"].has_error("muscle_group"))
        response = self.client.post(
            page, {**data, "muscle_group": "chest", "pain_level": 11}
        )
        self.assertTrue(response.context["form"].has_error("pain_level"))

    def test_clearing_an_injury(self):
        injury = self.make_injury()
        page = reverse("assessments:injury_resolve", args=[injury.pk])
        self.client.force_login(self.trainer.user)
        self.assertEqual(self.client.get(page).status_code, 405)
        self.client.force_login(make_trainer().user)
        self.assertEqual(self.client.post(page).status_code, 404)
        self.client.force_login(self.member.user)
        self.assertContains(self.client.post(page, follow=True), "Your trainer clears")
        injury.refresh_from_db()
        self.assertTrue(injury.is_active)
        self.client.force_login(self.trainer.user)
        self.client.post(page)
        injury.refresh_from_db()
        self.assertFalse(injury.is_active)

    def test_member_logs_pain_for_own_open_injury(self):
        injury = self.make_injury()
        page = reverse("assessments:pain_checkin", args=[injury.pk])
        self.client.force_login(self.stranger.user)
        self.assertEqual(self.client.get(page).status_code, 404)
        self.client.force_login(self.member.user)
        self.assertContains(self.client.get(page), "Log your pain")
        self.assertRedirects(
            self.client.post(page, {"pain_level": 3}), reverse("assessments:list")
        )
        self.assertEqual(PainCheckIn.objects.get().pain_level, 3)
        injury.resolve()
        self.assertEqual(self.client.get(page).status_code, 404)

    def test_trainer_makes_a_rehab_plan(self):
        injury = self.make_injury()
        self.client.force_login(self.trainer.user)
        page = reverse("assessments:rehab_create")
        response = self.client.get(page, {"injury": injury.pk})
        self.assertContains(response, "Wall sit")
        self.client.post(page, self.rehab_data(injury))
        plan = RehabPlan.objects.get()
        self.assertEqual(plan.member, self.member)
        self.assertEqual(plan.exercises.get().sets, 3)

    def test_rehab_plan_needs_exercises_and_an_own_client(self):
        injury = self.make_injury()
        self.client.force_login(self.trainer.user)
        page = reverse("assessments:rehab_create")
        response = self.client.post(
            page, self.rehab_data(injury, **{"exercises-TOTAL_FORMS": 0})
        )
        self.assertContains(response, "Add at least one exercise")
        response = self.client.post(page, self.rehab_data(injury, weeks=40))
        self.assertTrue(response.context["form"].has_error("weeks"))
        response = self.client.post(
            page, self.rehab_data(self.make_injury(self.stranger))
        )
        self.assertTrue(response.context["form"].has_error("injury"))
        self.assertFalse(RehabPlan.objects.exists())

    def test_rehab_page_without_open_injuries(self):
        self.client.force_login(self.trainer.user)
        response = self.client.get(reverse("assessments:rehab_create"))
        self.assertContains(response, "None of your clients has an open injury")

    def test_rehab_detail_is_private(self):
        plan = self.make_plan()
        PainCheckIn.objects.create(
            member=self.member,
            injury=plan.injury,
            pain_level=3,
            notes="Better",
            date=timezone.localdate() - timedelta(days=9),
        )
        page = reverse("assessments:rehab_detail", args=[plan.pk])
        for user, status in (
            (self.member.user, 200),
            (self.trainer.user, 200),
            (self.stranger.user, 404),
        ):
            self.client.force_login(user)
            self.assertEqual(self.client.get(page).status_code, status)
        self.client.force_login(self.member.user)
        response = self.client.get(page)
        self.assertContains(response, "Wall sit")
        self.assertContains(response, "Your weekly pain check is due")
