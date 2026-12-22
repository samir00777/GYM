import json
from datetime import timedelta
from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.core.testing import make_member, make_trainer, make_user
from apps.nutrition import demo
from apps.nutrition.models import (
    Food,
    FoodLog,
    MealPlan,
    MealPlanItem,
    NutritionTarget,
    Recipe,
    WaterLog,
)
from apps.training.models import ClientAssignment

from .test_models import make_full_member

HTMX = {"HX-Request": "true"}


def make_photo():
    data = BytesIO()
    Image.new("RGB", (8, 8)).save(data, "PNG")
    return SimpleUploadedFile("plate.png", data.getvalue(), "image/png")


class NutritionViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        demo.load_foods()
        cls.dal = Food.objects.get(name="Dal tadka")
        cls.member = make_member()
        cls.today = timezone.localdate()
        cls.recipe = Recipe.objects.create(
            title="Chilla",
            slug="chilla",
            ingredients="Moong dal\nOil",
            steps="Blend\nCook",
            calories=215,
            protein_g=12,
            prep_minutes=20,
        )

    def setUp(self):
        self.client.force_login(self.member.user)

    def url(self, name, *args):
        return reverse(f"nutrition:{name}", args=args)

    def make_plan(self, title="Veg plan", **fields):
        plan = MealPlan.objects.create(
            title=title,
            slug=title.lower().replace(" ", "-"),
            **{
                "diet_type": "VEG",
                "goal": "BALANCED",
                "calories": 2000,
                "is_published": True,
                **fields,
            },
        )
        MealPlanItem.objects.create(
            meal_plan=plan, meal="LUNCH", food=self.dal, quantity=2
        )
        MealPlanItem.objects.create(
            meal_plan=plan, meal="BREAKFAST", recipe=self.recipe
        )
        return plan

    def food_data(self, **changes):
        return {
            "food": self.dal.pk,
            "quantity": "1.5",
            "meal": "LUNCH",
            "date": self.today.isoformat(),
            **changes,
        }

    def test_pages_need_a_login_and_the_right_role(self):
        member_pages = [
            "diary",
            "add_food",
            "barcode",
            "meal_photo",
            "targets",
            "assistant",
        ]
        for name in [*member_pages, "food_search", "meal_plans"]:
            page = self.url(name)
            with self.subTest(name):
                self.client.logout()
                self.assertRedirects(
                    self.client.get(page),
                    f"{reverse('accounts:login')}?next={page}",
                    fetch_redirect_response=False,
                )
        self.client.force_login(make_trainer().user)
        for name in member_pages:
            self.assertEqual(self.client.get(self.url(name)).status_code, 403, name)
        response = self.client.get(self.url("food_search"))
        self.assertContains(response, "Aloo gobi")
        self.assertNotContains(response, 'name="quantity"')
        self.client.force_login(make_user("FRONT_DESK"))
        self.assertEqual(self.client.get(self.url("food_search")).status_code, 403)

    def test_diary_without_data(self):
        response = self.client.get(self.url("diary"))
        self.assertContains(response, "You have no daily targets yet")
        self.assertContains(response, "Nothing logged", 4)
        self.assertEqual(response.context["rings"], [])

    def test_diary_shows_rings_and_only_own_food(self):
        NutritionTarget.objects.create(member=self.member, calories=1600)
        for member in (self.member, make_member()):
            FoodLog.objects.create(
                member=member, food=self.dal, meal="LUNCH", quantity=5
            )
        response = self.client.get(self.url("diary"))
        self.assertEqual(response.context["totals"]["calories"], 800)
        self.assertEqual(response.context["rings"][0]["percent"], 50)
        self.assertContains(response, "800 kcal left")

    def test_diary_falls_back_to_today_for_a_wrong_or_future_date(self):
        for value in ("nonsense", (self.today + timedelta(days=3)).isoformat()):
            response = self.client.get(self.url("diary"), {"date": value})
            self.assertEqual(response.context["day"], self.today)
        yesterday = self.today - timedelta(days=1)
        response = self.client.get(self.url("diary"), {"date": yesterday.isoformat()})
        self.assertEqual(response.context["next_day"], self.today)

    def test_unsaved_targets_come_from_the_profile(self):
        self.client.force_login(make_full_member().user)
        response = self.client.get(self.url("diary"))
        self.assertContains(response, "These targets come from your profile")
        self.assertFalse(NutritionTarget.objects.exists())

    def test_water_and_remove(self):
        page = self.url("diary")
        self.client.post(page, {"water": "500"})
        response = self.client.post(page, {"water": "250"}, headers=HTMX)
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, "750 ml")
        self.client.post(page, {"water": "99999"})
        self.assertEqual(WaterLog.objects.get().ml, 750)

        log = FoodLog.objects.create(member=self.member, food=self.dal, meal="LUNCH")
        self.client.post(page, {"remove": log.pk})
        self.assertFalse(FoodLog.objects.exists())

    def test_removing_the_food_of_somebody_else_is_404(self):
        log = FoodLog.objects.create(member=make_member(), food=self.dal, meal="LUNCH")
        for value in (log.pk, "x"):
            response = self.client.post(self.url("diary"), {"remove": value})
            self.assertEqual(response.status_code, 404)
        self.assertTrue(FoodLog.objects.filter(pk=log.pk).exists())

    def test_add_food_with_and_without_htmx(self):
        page = self.url("add_food")
        response = self.client.get(page, {"food": self.dal.pk, "meal": "DINNER"})
        self.assertEqual(response.context["form"].initial["meal"], "DINNER")
        response = self.client.post(page, self.food_data())
        self.assertRedirects(response, f"{self.url('diary')}?date={self.today}")
        self.assertEqual(FoodLog.objects.get().member, self.member)
        response = self.client.post(page, self.food_data(), headers=HTMX)
        self.assertEqual(response.status_code, 204)
        events = json.loads(response["HX-Trigger"])
        self.assertEqual(events["gainz:toast"], "Dal tadka added to lunch.")
        self.assertIn("gainz:diary", events)

    def test_add_food_refuses_bad_amounts_and_future_days(self):
        page = self.url("add_food")
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        for field, value in (
            ("quantity", "0"),
            ("quantity", "21"),
            ("date", tomorrow),
            ("food", "999999"),
        ):
            response = self.client.post(page, self.food_data(**{field: value}))
            self.assertTrue(response.context["form"].has_error(field), field)
        response = self.client.post(page, self.food_data(quantity="0"), headers=HTMX)
        self.assertNotIn("gainz:diary", json.loads(response["HX-Trigger"]))
        self.assertFalse(FoodLog.objects.exists())

    def test_food_search(self):
        page = self.url("food_search")
        response = self.client.get(page)
        self.assertEqual(len(response.context["foods"]), 12)
        self.assertContains(response, "Values are approximate")
        self.assertContains(response, "Page 1 of")
        for words in ("tadka dal", "\u0926\u093e\u0932 \u0924\u0921\u093c\u0915\u093e"):
            response = self.client.get(page, {"q": words}, headers=HTMX)
            self.assertTemplateNotUsed(response, "base.html")
            self.assertEqual(
                [food.name for food in response.context["foods"]], ["Dal tadka"]
            )
        self.assertContains(self.client.get(page, {"q": "pizza"}), "No food matches")

    def test_food_search_filters_by_diet(self):
        page = self.url("food_search")
        response = self.client.get(page, {"q": "chicken", "diet": "veg"})
        self.assertEqual(len(response.context["foods"]), 0)
        response = self.client.get(page, {"q": "dal", "diet": "jain"})
        self.assertTrue(all(food.is_jain for food in response.context["foods"]))
        self.assertNotContains(response, "Dal tadka")
        response = self.client.get(page, {"q": "a", "embedded": "1"})
        self.assertContains(response, "See all")
        self.assertNotContains(response, "Page 1 of")

    def test_barcode(self):
        page = self.url("barcode")
        Food.objects.filter(pk=self.dal.pk).update(barcode="8901234567890")
        self.assertContains(self.client.get(page), "Barcode number")
        response = self.client.get(page, {"code": "8901234567890"}, headers=HTMX)
        self.assertContains(response, "Dal tadka")
        response = self.client.get(page, {"code": "8900000000000"})
        self.assertContains(response, "Only foods that our staff gave a barcode")
        # Foods without a barcode must never match an empty or short code.
        self.assertContains(self.client.get(page, {"code": "12"}), "8 to 14 digits")
        self.assertIsNone(self.client.get(page, {"code": ""}).context["food"])

    def test_photo_page_is_honest_while_estimates_are_off(self):
        page = self.url("meal_photo")
        response = self.client.get(page, {"meal": "DINNER"})
        self.assertContains(response, "Photo estimates are switched off")
        self.assertNotContains(response, 'type="file"')
        self.assertContains(response, '<option value="DINNER" selected>')
        response = self.client.post(page, {"photo": make_photo(), "meal": "LUNCH"})
        self.assertContains(response, "not checked and not stored")

    @override_settings(AI_MEAL_PHOTO_ENABLED=True)
    def test_photo_page_with_a_provider(self):
        page = self.url("meal_photo")
        self.assertContains(self.client.get(page), 'type="file"')
        provider = "apps.nutrition.services.meal_photo_provider"
        with mock.patch(provider, return_value=[{"name": "Dal tadka"}]):
            response = self.client.post(page, {"photo": make_photo(), "meal": "LUNCH"})
        self.assertContains(response, "These are guesses")
        self.assertContains(response, "Dal tadka")
        with mock.patch(provider, return_value=[]):
            response = self.client.post(page, {"photo": make_photo(), "meal": "LUNCH"})
        self.assertContains(response, "did not recognise any food")
        fake = SimpleUploadedFile("plate.png", b"not a picture", "image/png")
        response = self.client.post(page, {"photo": fake, "meal": "LUNCH"})
        self.assertTrue(response.context["form"].has_error("photo"))

    def test_meal_plans_empty_and_filtered(self):
        page = self.url("meal_plans")
        self.assertContains(self.client.get(page), "No meal plans have been published")
        self.make_plan()
        self.make_plan("Jain plan", diet_type="JAIN")
        self.make_plan("Draft plan", is_published=False)
        response = self.client.get(page)
        self.assertEqual(len(response.context["plans"]), 2)
        self.assertContains(response, "Chilla")
        response = self.client.get(page, {"diet": "JAIN"}, headers=HTMX)
        self.assertEqual([p.title for p in response.context["plans"]], ["Jain plan"])
        response = self.client.get(page, {"diet": "VEGAN"})
        self.assertContains(response, "No meal plan matches")

    def test_meal_plan_detail_adds_up_the_day(self):
        plan = self.make_plan()
        response = self.client.get(plan.get_absolute_url())
        self.assertEqual(response.context["days"][0]["calories"], 2 * 160 + 215)
        self.assertContains(response, "Add to today")
        MealPlanItem.objects.all().delete()
        response = self.client.get(plan.get_absolute_url())
        self.assertContains(response, "This plan has no meals yet")

    def test_unpublished_plan_is_for_the_coached_member_only(self):
        plan = self.make_plan(is_published=False)
        self.assertEqual(self.client.get(plan.get_absolute_url()).status_code, 404)
        assignment = ClientAssignment.objects.create(
            trainer=make_trainer(), member=self.member, meal_plan=plan
        )
        self.assertEqual(self.client.get(plan.get_absolute_url()).status_code, 200)
        response = self.client.get(self.url("meal_plans"))
        self.assertContains(response, "From your trainer")
        assignment.is_active = False
        assignment.save()
        self.assertEqual(self.client.get(plan.get_absolute_url()).status_code, 404)

    def test_recipe(self):
        plan = self.make_plan()
        self.make_plan("Hidden plan", is_published=False)
        response = self.client.get(self.recipe.get_absolute_url())
        self.assertEqual(response.context["steps"], ["Blend", "Cook"])
        self.assertEqual(list(response.context["plans"]), [plan])

    def test_targets_are_checked_and_saved(self):
        page = self.url("targets")
        response = self.client.get(page)
        self.assertContains(response, "height, weight, date of birth, gender")
        good = {
            "calories": 2000,
            "protein_g": 120,
            "carbs_g": 230,
            "fat_g": 65,
            "water_ml": 3000,
        }
        self.assertRedirects(self.client.post(page, good), self.url("diary"))
        self.assertEqual(self.member.nutrition_target.protein_g, 120)
        for changes, field in (
            ({"calories": 900}, "calories"),
            ({"protein_g": 400}, "__all__"),
            ({"water_ml": 50}, "water_ml"),
        ):
            response = self.client.post(page, good | changes)
            self.assertTrue(response.context["form"].has_error(field), field)

    def test_targets_from_the_profile(self):
        page = self.url("targets")
        response = self.client.post(page, {"recalculate": "1"}, follow=True)
        self.assertContains(response, "Your profile lacks some data")
        member = make_full_member()
        self.client.force_login(member.user)
        worked_out = self.client.get(page).context["worked_out"]
        self.client.post(page, {"recalculate": "1"})
        self.assertEqual(member.nutrition_target.calories, worked_out["calories"])

    def test_assistant(self):
        page = self.url("assistant")
        self.assertContains(self.client.get(page), "not medical advice")
        response = self.client.post(page, {"question": "How much protein?"})
        self.assertContains(response, "Today you logged 0 g protein")
        response = self.client.post(page, {"question": "<b>hm</b>"}, headers=HTMX)
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, "&lt;b&gt;hm")
        self.assertContains(response, "I do not know the answer")
        response = self.client.post(page, {"question": " a "}, headers=HTMX)
        self.assertContains(response, "Write your question")
