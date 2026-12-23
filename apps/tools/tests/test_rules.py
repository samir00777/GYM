"""Calculators know a member's own numbers."""

from django.test import TestCase
from django.urls import reverse

from apps.nutrition.models import NutritionTarget
from apps.nutrition.tests.test_models import make_full_member
from apps.tools.forms import CalorieForm
from apps.tools.services import initial_from_profile


class ToolRuleTests(TestCase):
    def test_no_goal_no_weight_warning(self):
        form = CalorieForm({"age": 16, "height_cm": 180, "weight_kg": 45})
        self.assertNotIn("doctor", str(form.errors))

    def test_calories_come_from_the_members_target(self):
        member = make_full_member()
        NutritionTarget.objects.create(
            member=member,
            calories=2345,
            protein_g=150,
            carbs_g=250,
            fat_g=70,
            water_ml=2500,
        )
        self.assertEqual(initial_from_profile(member.user)["calories"], 2345)
        self.client.force_login(member.user)
        page = self.client.get(reverse("tools:calculator", args=["macros"]))
        self.assertContains(page, "2345")
