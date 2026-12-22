from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_member, make_trainer, make_user
from apps.nutrition.models import NutritionTarget
from apps.tools.models import SavedCalculation
from apps.tools.services import CALCULATORS

VALID = {
    "bmi": {"height_cm": 175, "weight_kg": 70},
    "calories": {
        "age": 30,
        "gender": "M",
        "height_cm": 180,
        "weight_kg": 80,
        "activity": "MODERATE",
        "goal": "LOSE_FAT",
    },
    "macros": {"calories": 2000, "goal": "LOSE_FAT", "diet_type": "JAIN"},
    "body-fat": {
        "gender": "F",
        "height_cm": 165,
        "neck_cm": 32,
        "waist_cm": 70,
        "hips_cm": 95,
    },
    "one-rep-max": {"weight_kg": 100, "reps": 10},
    "heart-rate": {"age": 30, "resting_hr": 60},
    "water": {"weight_kg": 70, "activity_minutes": 60},
}
SHOWN = {
    "bmi": "22.9",
    "calories": "2259",
    "macros": "150 g",
    "body-fat": "24.9%",
    "one-rep-max": "133.3 kg",
    "heart-rate": "125 to 138",
    "water": "3150 ml",
}


class ToolsViewTests(TestCase):
    def page(self, slug):
        return reverse("tools:calculator", args=[slug])

    def test_index_is_public_and_lists_every_tool(self):
        response = self.client.get(reverse("tools:index"))
        for slug in CALCULATORS:
            self.assertContains(response, self.page(slug))
        self.assertNotContains(response, "Your saved results")

    def test_every_calculator_works_without_a_login(self):
        self.assertEqual(set(VALID), set(CALCULATORS))
        for slug, data in VALID.items():
            with self.subTest(slug):
                self.assertContains(self.client.get(self.page(slug)), "Calculate")
                response = self.client.post(self.page(slug), data)
                self.assertContains(response, SHOWN[slug])
                self.assertContains(response, "Log in to save this result")
        self.assertFalse(SavedCalculation.objects.exists())

    def test_unknown_calculator_is_404(self):
        self.assertEqual(self.client.get(self.page("vo2")).status_code, 404)

    def test_wrong_numbers_are_refused(self):
        wrong = [
            ("bmi", {"height_cm": 250, "weight_kg": 25}, None),
            ("calories", {"age": 16}, "goal"),
            ("calories", {"weight_kg": 50}, "goal"),
            ("macros", {"calories": 700}, "calories"),
            ("body-fat", {"hips_cm": ""}, "hips_cm"),
            ("body-fat", {"waist_cm": 41, "neck_cm": 45}, "waist_cm"),
            ("body-fat", {"gender": "M", "waist_cm": 40, "neck_cm": 39}, None),
            ("one-rep-max", {"reps": 20}, "reps"),
            ("heart-rate", {"age": 5}, "age"),
            ("water", {"weight_kg": 5}, "weight_kg"),
        ]
        for slug, changes, field in wrong:
            with self.subTest(slug=slug, changes=changes):
                response = self.client.post(self.page(slug), VALID[slug] | changes)
                self.assertTrue(response.context["form"].has_error(field or "__all__"))
                self.assertNotIn("result", response.context)

    def test_htmx_gets_the_partial(self):
        response = self.client.post(
            self.page("bmi"), VALID["bmi"], headers={"HX-Request": "true"}
        )
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, "22.9")

    def test_saving_needs_a_login_and_returns_to_the_calculator(self):
        data = {"calculator": "bmi", **VALID["bmi"]}
        response = self.client.post(reverse("tools:save"), data)
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={self.page('bmi')}",
            fetch_redirect_response=False,
        )
        self.assertFalse(SavedCalculation.objects.exists())

    def test_saving_checks_the_inputs_again(self):
        user = make_user()
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("tools:save")).status_code, 405)
        self.client.post(
            reverse("tools:save"),
            {"calculator": "bmi", **VALID["bmi"], "bmi": 99},
        )
        self.assertEqual(SavedCalculation.objects.get().result["bmi"], 22.9)
        self.client.post(reverse("tools:save"), {"calculator": "bmi", "height_cm": "x"})
        self.assertEqual(SavedCalculation.objects.count(), 1)
        self.assertContains(self.client.get(self.page("bmi")), "BMI 22.9")
        self.assertContains(self.client.get(reverse("tools:index")), "BMI 22.9")

    def test_member_sets_food_targets(self):
        member = make_member()
        self.client.force_login(member.user)
        response = self.client.post(self.page("calories"), VALID["calories"])
        self.assertContains(response, "use as my food targets")
        response = self.client.post(
            reverse("tools:save"),
            {"calculator": "calories", "set_targets": "1", **VALID["calories"]},
        )
        self.assertRedirects(response, reverse("nutrition:targets"))
        self.assertEqual(member.nutrition_target.calories, 2259)

    def test_trainer_has_no_food_targets(self):
        self.client.force_login(make_trainer().user)
        response = self.client.post(self.page("calories"), VALID["calories"])
        self.assertNotContains(response, "use as my food targets")
        self.client.post(
            reverse("tools:save"),
            {"calculator": "calories", "set_targets": "1", **VALID["calories"]},
        )
        self.assertFalse(NutritionTarget.objects.exists())

    def test_people_delete_only_their_own_results(self):
        owner, other = make_user(), make_user()
        saved = SavedCalculation.objects.create(user=owner, calculator="bmi")
        self.client.force_login(other)
        for value in (saved.pk, "x"):
            response = self.client.post(reverse("tools:save"), {"delete": value})
            self.assertEqual(response.status_code, 404)
        self.client.force_login(owner)
        self.client.post(reverse("tools:save"), {"delete": saved.pk})
        self.assertFalse(SavedCalculation.objects.exists())
