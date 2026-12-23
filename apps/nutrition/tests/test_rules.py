"""Every topic of the food assistant, and the parts of the diary that depend on time."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import make_member, make_trainer, make_user
from apps.nutrition import services
from apps.nutrition.models import DietType, Food, FoodLog, MealPlan
from apps.nutrition.views import readable_plans

from .test_models import make_full_member


class NutritionRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = make_member()
        cls.foods = [
            Food.objects.create(
                name=name,
                calories=100,
                protein_g=protein,
                carbs_g=10,
                fat_g=5,
                fibre_g=4,
                is_veg=veg,
                is_indian=number % 2 == 0,
            )
            for number, (name, protein, veg) in enumerate(
                [
                    ("Paneer", 18, True),
                    ("Boiled egg", 13, False),
                    ("Chicken", 27, False),
                ]
            )
        ]

    def ask(self, question, member=None):
        return services.answer_nutrition_question(member or self.member, question)

    def test_topics(self):
        for question, words in {
            "How much fat should I eat?": "ghee",
            "Which foods have fibre?": "25 to 35 g",
            "I am vegan": "vitamin B12",
            "I follow a Jain diet": "Without onion|Food without onion",
            "I am vegetarian": "dal or beans",
            "What about eggetarian food?": "egg",
            "How am I doing today?": "Open Targets",
        }.items():
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertRegex(answer, words)
                self.assertNotIn("I do not know", answer)
        self.assertIn("I do not know", self.ask("Who won the match?"))
        self.assertIsNone(services.nutrition_ai_provider(self.member, "Hello"))

    def test_today_with_targets(self):
        answer = self.ask("How am I doing today?", make_full_member())
        self.assertIn("kcal", answer)
        self.assertNotIn("Open Targets", answer)

    def test_eggetarian_list_has_eggs_but_no_chicken(self):
        foods = services.protein_foods(DietType.EGGETARIAN)
        self.assertIn("Boiled egg", foods)
        self.assertNotIn("Chicken", foods)

    def test_meal_of_the_hour(self):
        now = timezone.localtime()
        for hour, meal in (
            (8, "BREAKFAST"),
            (13, "LUNCH"),
            (17, "SNACK"),
            (21, "DINNER"),
        ):
            with mock.patch(
                "apps.nutrition.services.timezone.localtime",
                return_value=now.replace(hour=hour),
            ):
                self.assertEqual(services.default_meal(), meal)

    def test_recent_foods_stop_at_the_limit(self):
        for food in self.foods:
            log = FoodLog.objects.create(
                member=self.member,
                food=food,
                quantity=Decimal("1.5"),
                date=timezone.localdate() - timedelta(days=1),
            )
        self.assertEqual(log.calories(), 150)
        self.assertEqual(len(services.recent_foods(self.member, limit=2)), 2)

    def test_food_search_for_indian_food(self):
        self.client.force_login(self.member.user)
        page = self.client.get(reverse("nutrition:food_search"), {"indian": 1})
        self.assertContains(page, "Paneer")
        self.assertNotContains(page, "Boiled egg")

    def test_who_reads_which_plan(self):
        trainer = make_trainer()
        fields = {"calories": 2000, "diet_type": "VEG", "goal": "BALANCED"}
        draft = MealPlan.objects.create(
            title="Draft", slug="draft", author=trainer.user, **fields
        )
        public = MealPlan.objects.create(
            title="Public", slug="public", is_published=True, **fields
        )
        for user, plans in (
            (trainer.user, {draft, public}),
            (make_user("ADMIN"), {draft, public}),
            (make_trainer().user, {public}),
            (self.member.user, {public}),
        ):
            self.assertEqual(set(readable_plans(user)), plans, user.role)
        self.client.force_login(self.member.user)
        url = reverse("nutrition:meal_plans")
        self.assertContains(self.client.get(url, {"goal": "BALANCED"}), "Public")
        page = self.client.get(url, {"goal": "LOSE_FAT"})
        self.assertNotContains(page, public.get_absolute_url())

    def test_plan_with_a_recipe_that_was_deleted(self):
        plan = MealPlan.objects.create(
            title="Plan", slug="plan", calories=2000, diet_type="VEG", is_published=True
        )
        plan.items.create(meal="LUNCH")
        plan.items.create(meal="LUNCH", food=self.foods[0], quantity=2)
        self.client.force_login(self.member.user)
        page = self.client.get(plan.get_absolute_url())
        self.assertContains(page, "Paneer")
        self.assertEqual(page.context["days"][0]["calories"], 200)
