from math import log10

from django.test import TestCase

from apps.core.testing import make_member, make_user
from apps.tools import calculators as calc
from apps.tools.models import SavedCalculation
from apps.tools.services import (
    CALCULATORS,
    initial_from_profile,
    save_calculation,
    saved_results,
    set_targets_from_calories,
)


class ToolsModelTests(TestCase):
    """Formulas are checked against values worked out from the published versions."""

    def test_bmi_and_categories(self):
        self.assertEqual(calc.calc_bmi(175, 70), 22.9)
        limits = [
            (18.4, "Underweight", "Underweight"),
            (18.5, "Normal", "Normal"),
            (23, "Normal", "Overweight"),
            (25, "Overweight", "Obese"),
            (30, "Obese", "Obese"),
        ]
        for bmi, world, asian in limits:
            with self.subTest(bmi):
                self.assertEqual(calc.bmi_category(bmi), world)
                self.assertEqual(calc.bmi_category(bmi, asian=True), asian)

    def test_bmr_mifflin_st_jeor(self):
        # 10 x 80 + 6.25 x 180 - 5 x 30 + 5
        self.assertEqual(calc.calc_bmr(30, "M", 180, 80), 1780)
        # 10 x 60 + 6.25 x 165 - 5 x 30 - 161 = 1320.25
        self.assertEqual(calc.calc_bmr(30, "F", 165, 60), 1320)
        self.assertEqual(calc.calc_bmr(30, "O", 180, 80), 1697)

    def test_tdee_and_goal(self):
        self.assertEqual(calc.calc_tdee(1780, "MODERATE"), 2759)
        self.assertEqual(calc.calorie_target(2759, "LOSE_FAT", "M"), 2259)
        self.assertEqual(calc.calorie_target(2759, "BUILD_MUSCLE", "M"), 3059)
        self.assertEqual(calc.calorie_target(1500, "LOSE_FAT", "F"), 1200)
        self.assertEqual(calc.calorie_target(1100, "LOSE_FAT", "F"), 1100)

    def test_one_rep_max_epley(self):
        self.assertEqual(calc.calc_one_rep_max(100, 10), 133.3)
        self.assertEqual(calc.calc_one_rep_max(100, 1), 100)
        self.assertEqual(calc.rep_table(133.3)[3], {"reps": 10, "weight": 100.0})

    def test_body_fat_us_navy_metric(self):
        self.assertEqual(calc.calc_body_fat_navy("M", 180, 38, 85), 16.1)
        self.assertEqual(calc.calc_body_fat_navy("F", 165, 32, 70, 95), 24.9)

    def test_body_fat_agrees_with_the_published_inch_version(self):
        man = 86.010 * log10((85 - 38) / 2.54) - 70.041 * log10(180 / 2.54) + 36.76
        woman = (
            163.205 * log10((70 + 95 - 32) / 2.54) - 97.684 * log10(165 / 2.54) - 78.387
        )
        self.assertAlmostEqual(
            calc.calc_body_fat_navy("M", 180, 38, 85), man, delta=0.5
        )
        self.assertAlmostEqual(
            calc.calc_body_fat_navy("F", 165, 32, 70, 95), woman, delta=0.5
        )

    def test_macros_add_up_to_the_calories(self):
        for goal in calc.MACRO_SPLITS:
            macros = calc.calc_macros(2400, goal, "JAIN")
            energy = (
                4 * macros["protein_g"] + 4 * macros["carbs_g"] + 9 * macros["fat_g"]
            )
            self.assertAlmostEqual(energy, 2400, delta=10)
        self.assertEqual(calc.calc_macros(2000, "LOSE_FAT")["protein_g"], 150)
        self.assertNotIn("eggs", macros["protein_foods"])

    def test_heart_rate_zones_karvonen(self):
        zones = calc.calc_heart_rate_zones(30, 60)
        self.assertEqual(zones["max_hr"], 190)
        # 60 + 50% and 60% of 130; the top zone ends at the maximum
        self.assertEqual(
            (zones["zones"][0]["low"], zones["zones"][0]["high"]), (125, 138)
        )
        self.assertEqual(zones["zones"][4]["high"], 190)

    def test_water(self):
        self.assertEqual(calc.calc_water_intake(70), 2450)
        self.assertEqual(calc.calc_water_intake(70, 60), 3150)

    def test_saved_result_is_worked_out_from_the_inputs(self):
        user = make_user()
        saved = save_calculation(
            user, CALCULATORS["one-rep-max"], {"weight_kg": 100, "reps": 10}
        )
        saved.refresh_from_db()
        self.assertEqual(saved.result["one_rep_max"], 133.3)
        self.assertIn("one-rep-max", str(saved))

    def test_saved_results_belong_to_the_user_and_skip_unknown_tools(self):
        user, other = make_user(), make_user()
        data = {"weight_kg": 70, "activity_minutes": 0}
        save_calculation(user, CALCULATORS["water"], data)
        save_calculation(other, CALCULATORS["water"], data)
        SavedCalculation.objects.create(user=user, calculator="gone")
        results = saved_results(user)
        self.assertEqual([item["headline"] for item in results], ["2450 ml a day"])
        self.assertEqual(saved_results(user, "bmi"), [])

    def test_calorie_result_becomes_the_food_target(self):
        member = make_member()
        result = CALCULATORS["calories"].run(
            {
                "age": 30,
                "gender": "M",
                "height_cm": 180,
                "weight_kg": 80,
                "activity": "MODERATE",
                "goal": "BALANCED",
            }
        )
        set_targets_from_calories(member, result)
        member.nutrition_target.refresh_from_db()
        self.assertEqual(member.nutrition_target.calories, 2759)
        self.assertEqual(member.nutrition_target.water_ml, 3000)

    def test_forms_start_with_the_profile(self):
        member = make_member(height_cm=170, weight_kg=65, goal="GET_FIT")
        initial = initial_from_profile(member.user)
        self.assertEqual((initial["height_cm"], initial["goal"]), (170, "BALANCED"))
        self.assertNotIn("age", initial)
