import json
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.testing import make_member, make_trainer
from apps.nutrition import demo
from apps.nutrition.models import (
    Food,
    FoodLog,
    MealPlan,
    MealPlanItem,
    NutritionTarget,
    WaterLog,
)
from apps.nutrition.services import (
    ASK_A_DOCTOR,
    add_water,
    answer_nutrition_question,
    daily_totals,
    estimate_meal_from_photo,
    get_targets,
    macro_targets_for_goal,
    recent_foods,
)


def born(age):
    return timezone.localdate().replace(month=1, day=1) - timedelta(days=366 * age)


def make_full_member(**fields):
    """A member whose profile is complete enough for targets."""
    member = make_member(**{"height_cm": 180, "weight_kg": 80, **fields})
    member.user.gender = "M"
    member.user.date_of_birth = born(30)
    member.user.save()
    return member


class NutritionModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        demo.load_foods()
        cls.dal = Food.objects.get(name="Dal tadka")
        cls.member = make_member()
        cls.today = timezone.localdate()

    def log(self, food=None, quantity=1, member=None, **fields):
        return FoodLog.objects.create(
            member=member or self.member,
            food=food or self.dal,
            quantity=quantity,
            **{"meal": "LUNCH", **fields},
        )

    def test_macros_for_a_number_of_servings(self):
        macros = self.dal.macros_for(Decimal("1.5"))
        self.assertEqual(macros["calories"], 240)
        self.assertEqual(macros["protein_g"], Decimal("12.0"))

    def test_daily_totals_count_one_member_and_one_day(self):
        self.log(quantity=2)
        self.log(date=self.today - timedelta(days=1))
        self.log(member=make_member())
        totals = daily_totals(self.member, self.today)
        self.assertEqual(totals["calories"], 320)
        self.assertEqual(totals["protein_g"], Decimal("16.0"))
        self.assertEqual(
            set(totals), {"calories", "protein_g", "carbs_g", "fat_g", "fibre_g"}
        )
        self.assertEqual(daily_totals(make_member(), self.today)["calories"], 0)

    def test_recent_foods_have_no_repeats_and_newest_first(self):
        roti = Food.objects.get(name="Roti (whole wheat)")
        self.log(date=self.today - timedelta(days=2))
        self.log(quantity=2)
        self.log(roti, date=self.today - timedelta(days=1))
        recent = recent_foods(self.member)
        self.assertEqual([log.food for log in recent], [self.dal, roti])
        self.assertEqual(recent[0].quantity, 2)

    def test_water_stays_between_nothing_and_ten_litres(self):
        self.assertEqual(add_water(self.member, self.today, 500).ml, 500)
        self.assertEqual(add_water(self.member, self.today, -750).ml, 0)
        self.assertEqual(add_water(self.member, self.today, 20000).ml, 10000)
        self.assertEqual(WaterLog.objects.count(), 1)

    def test_targets_follow_goal_and_level(self):
        member = make_full_member(goal="LOSE_FAT", experience_level="INTERMEDIATE")
        age = member.user.age()
        burned = round(round(10 * 80 + 6.25 * 180 - 5 * age + 5) * 1.55)
        targets = macro_targets_for_goal(member)
        self.assertEqual(targets["calories"], burned - 500)
        self.assertEqual(targets["water_ml"], 2800)
        member.goal, member.experience_level = "BUILD_MUSCLE", "BEGINNER"
        self.assertLess(macro_targets_for_goal(member)["calories"], burned + 300)

    def test_no_weight_loss_target_for_minors_or_low_weight(self):
        member = make_full_member(goal="LOSE_FAT")
        balanced = make_full_member(goal="GET_FIT")
        loss = macro_targets_for_goal(member)["calories"]
        self.assertLess(loss, macro_targets_for_goal(balanced)["calories"])
        for changed in (member, balanced):
            changed.weight_kg = 55
        self.assertEqual(
            macro_targets_for_goal(member), macro_targets_for_goal(balanced)
        )

    def test_recalculate_needs_a_full_profile(self):
        self.assertIsNone(get_targets(self.member))
        self.assertFalse(NutritionTarget(member=self.member).recalculate())
        self.assertFalse(NutritionTarget.objects.exists())
        member = make_full_member()
        self.assertTrue(NutritionTarget(member=member).recalculate())
        self.assertEqual(get_targets(member), NutritionTarget.objects.get())

    def test_photo_estimate_is_off_by_default(self):
        with mock.patch("apps.nutrition.services.meal_photo_provider") as provider:
            self.assertIsNone(estimate_meal_from_photo(object()))
            provider.assert_not_called()

    @override_settings(AI_MEAL_PHOTO_ENABLED=True)
    def test_photo_estimate_maps_guesses_to_our_foods(self):
        self.assertIsNone(estimate_meal_from_photo(object()))
        guesses = [{"name": "dal tadka", "quantity": 2}, {"name": "pizza"}]
        with mock.patch(
            "apps.nutrition.services.meal_photo_provider", return_value=guesses
        ):
            found = estimate_meal_from_photo(object())
        self.assertEqual(found, [{"food": self.dal, "quantity": 2}])

    def test_assistant_sends_medical_and_risky_questions_away(self):
        for question in (
            "What should I eat with diabetes?",
            "Is protein bad for my kidneys?",
            "Diet in pregnancy",
        ):
            self.assertEqual(
                answer_nutrition_question(self.member, question), ASK_A_DOCTOR
            )
        for question in ("Can I eat 500 calories a day?", "How long can I starve"):
            answer = answer_nutrition_question(self.member, question)
            self.assertIn("I cannot help with eating very little", answer)

    def test_assistant_uses_targets_and_diary(self):
        NutritionTarget.objects.create(member=self.member, protein_g=100)
        self.log(quantity=5)
        for question in ("How much protein do I need?", "What is left for today?"):
            answer = answer_nutrition_question(self.member, question)
            self.assertIn("Your target is 100 g protein a day", answer)
            self.assertIn("so 60 g is left", answer)
        add_water(self.member, self.today, 750)
        answer = answer_nutrition_question(self.member, "Am I drinking enough water?")
        self.assertIn("750 ml", answer)

    def test_assistant_topics(self):
        expected = {
            "What to eat before my workout?": "2 to 3 hours before training",
            "post workout meal": "20 to 40 g protein",
            "How do I lose belly fat?": "500 kcal a day less",
            "how to gain muscle": "300 kcal a day",
            "How many calories in masala dosa?": "Masala dosa, 1 piece (200 g): about 330",
            "\u0926\u093e\u0932 \u0924\u0921\u093c\u0915\u093e": "Dal tadka",
            "pani puri": "Pani puri, 6 pieces",
            "Is rice bad?": "Rice and roti are fine",
            "Who won the match?": "I do not know the answer to that",
        }
        for question, text in expected.items():
            with self.subTest(question):
                self.assertIn(text, answer_nutrition_question(self.member, question))

    def test_assistant_keeps_to_the_diet(self):
        jain = answer_nutrition_question(self.member, "Jain protein foods")
        self.assertIn("Soya chunks", jain)
        self.assertNotIn("Soya chaap", jain)
        self.assertNotIn("hicken", jain)
        vegan = answer_nutrition_question(self.member, "vegan protein")
        self.assertNotIn("Paneer", vegan.split("Protein per serving")[1])
        self.assertNotIn("Whey", vegan)

    def test_ai_provider_is_only_asked_when_switched_on(self):
        path = "apps.nutrition.services.nutrition_ai_provider"
        with mock.patch(path, return_value="From the service") as provider:
            answer_nutrition_question(self.member, "protein")
            provider.assert_not_called()
            with override_settings(AI_NUTRITION_ENABLED=True):
                self.assertEqual(
                    answer_nutrition_question(self.member, "protein"),
                    "From the service",
                )
                self.assertEqual(
                    answer_nutrition_question(self.member, "diabetes"), ASK_A_DOCTOR
                )
                self.assertEqual(provider.call_count, 1)

    def test_starter_foods_are_plausible(self):
        rows = json.loads(demo.FOODS_FILE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(rows), 80)
        not_jain = (
            "onion chicken egg fish mutton aloo garlic potato biryani samosa sambar"
        ).split()
        for row in rows:
            with self.subTest(row["name"]):
                energy = 4 * row["protein_g"] + 4 * row["carbs_g"] + 9 * row["fat_g"]
                self.assertAlmostEqual(
                    row["calories"], energy, delta=max(8, row["calories"] * 0.13)
                )
                self.assertTrue(row["name_hi"])
                self.assertNotIn("barcode", row)
                if row["is_jain"]:
                    self.assertTrue(row["is_veg"])
                    words = row["name"].lower().split()
                    self.assertFalse(set(words) & set(not_jain))

    def test_demo_plans_keep_their_diet_and_load_twice(self):
        members = [make_full_member() for _ in range(3)]
        ctx = SimpleNamespace(members=members, trainers=[make_trainer()])
        demo.load(ctx)
        counts = [
            model.objects.count()
            for model in (Food, FoodLog, MealPlan, MealPlanItem, WaterLog)
        ]
        demo.load(ctx)
        self.assertEqual(
            counts,
            [
                model.objects.count()
                for model in (Food, FoodLog, MealPlan, MealPlanItem, WaterLog)
            ],
        )
        items = MealPlanItem.objects.all()
        self.assertFalse(items.filter(meal_plan__diet_type="JAIN", food__is_jain=False))
        self.assertFalse(items.filter(meal_plan__diet_type="VEG", food__is_veg=False))
        self.assertFalse(
            items.filter(meal_plan__diet_type="VEGAN", food__name__icontains="paneer")
        )
        self.assertFalse(FoodLog.objects.filter(date__gt=date.today()))
