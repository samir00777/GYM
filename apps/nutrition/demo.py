"""Demo data: the starter food list, recipes, meal plans and some diaries."""

import json
from datetime import timedelta
from pathlib import Path
from random import Random

from django.utils import timezone

from apps.core.utils import generate_unique_slug

from .models import (
    Food,
    FoodLog,
    MealPlan,
    MealPlanItem,
    NutritionTarget,
    Recipe,
    WaterLog,
)

FOODS_FILE = Path(__file__).parent / "data" / "foods.json"

# title, calories, protein, minutes, ingredients, steps. Each is one serving.
RECIPES = [
    (
        "Plain moong dal chilla",
        215,
        12,
        20,
        "50 g split moong dal, soaked for 3 hours\n1 green chilli\n"
        "2 tablespoons chopped coriander\n1 pinch turmeric\nSalt\n1 teaspoon oil",
        "Drain the dal and blend it with the chilli, turmeric, salt and a little water "
        "to a smooth, pourable batter.\nStir in the coriander.\nHeat a non-stick pan "
        "and wipe it with half the oil.\nSpread half the batter thinly and cook it on "
        "medium heat until the edges lift, about 3 minutes.\nTurn it over and cook for "
        "2 minutes more.\nRepeat with the rest and eat with curd.",
    ),
    (
        "Moong dal khichdi with ghee",
        290,
        11,
        30,
        "35 g rice\n35 g split moong dal\n1 teaspoon ghee\nHalf a teaspoon cumin seeds\n"
        "1 pinch asafoetida\n1 pinch turmeric\nSalt\n400 ml water",
        "Wash the rice and dal together until the water runs clear.\nHeat the ghee in a "
        "small pressure cooker and let the cumin crackle.\nAdd the asafoetida, "
        "turmeric, rice and dal and stir for a minute.\nAdd the water and salt, close "
        "the lid and cook for 4 whistles.\nLet the pressure drop, stir, and thin it "
        "with hot water if you like it soft.",
    ),
    (
        "Pan-grilled paneer",
        260,
        21,
        20,
        "100 g low-fat paneer in thick slices\n2 tablespoons curd\n"
        "Half a teaspoon red chilli powder\nHalf a teaspoon roasted cumin powder\n"
        "1 teaspoon lemon juice\nSalt\n1 teaspoon oil",
        "Mix the curd, spices, lemon juice and salt.\nCoat the paneer and leave it for "
        "10 minutes.\nHeat the oil in a pan on medium heat.\nCook the slices for 2 to 3 "
        "minutes a side until they have brown spots.\nServe straight away, because "
        "paneer turns firm as it cools.",
    ),
    (
        "Soya chunks in tomato gravy",
        215,
        22,
        25,
        "40 g dry soya chunks\n150 g tomato puree\n1 small capsicum, chopped\n"
        "1 teaspoon oil\nHalf a teaspoon cumin seeds\n1 teaspoon coriander powder\n"
        "Half a teaspoon garam masala\nSalt",
        "Boil the soya chunks in salted water for 8 minutes, drain, rinse with cold "
        "water and squeeze them dry.\nHeat the oil and let the cumin crackle.\nAdd the "
        "tomato puree, coriander powder and salt and cook until it thickens.\nAdd the "
        "capsicum and soya with half a cup of water and simmer for 8 minutes.\nFinish "
        "with the garam masala.",
    ),
    (
        "Chicken breast with curd and spices",
        225,
        35,
        30,
        "150 g chicken breast\n2 tablespoons curd\n1 teaspoon ginger-garlic paste\n"
        "Half a teaspoon red chilli powder\nHalf a teaspoon garam masala\n"
        "1 teaspoon lemon juice\nSalt\n1 teaspoon oil",
        "Flatten the chicken to an even thickness.\nMix everything except the oil, coat "
        "the chicken and leave it in the fridge for at least 15 minutes.\nHeat the oil "
        "in a pan on medium heat.\nCook the chicken for 5 to 6 minutes a side, until no "
        "pink is left in the middle.\nLet it rest for 3 minutes before you slice it.",
    ),
    (
        "Overnight oats with banana",
        320,
        12,
        5,
        "40 g rolled oats\n150 ml toned milk\n50 g curd\nHalf a banana, sliced\n"
        "1 pinch cinnamon",
        "Stir the oats, milk, curd and cinnamon together in a jar.\nClose it and leave "
        "it in the fridge overnight.\nStir again in the morning, and add a little milk "
        "if it is too thick.\nPut the banana on top.",
    ),
]
RECIPE_OF_FOOD = {
    "Moong dal chilla (plain)": "Plain moong dal chilla",
    "Moong dal khichdi with ghee": "Moong dal khichdi with ghee",
    "Low-fat paneer": "Pan-grilled paneer",
    "Soya chunks (dry weight)": "Soya chunks in tomato gravy",
    "Grilled chicken breast": "Chicken breast with curd and spices",
}

# title, diet, goal, description, days. A day maps a meal to (food, servings).
PLANS = [
    (
        "Vegetarian fat loss",
        "VEG",
        "LOSE_FAT",
        "Dal, paneer and soya keep the protein up while rice, roti and oil stay small.",
        [
            {
                "BREAKFAST": [("Moong dal chilla (plain)", 1.5), ("Curd", 1)],
                "LUNCH": [
                    ("Roti (whole wheat)", 2),
                    ("Dal tadka", 1.5),
                    ("Mixed vegetable sabzi", 1),
                    ("Cucumber and tomato salad", 1),
                ],
                "SNACK": [("Greek yogurt, plain", 1.5), ("Guava", 1)],
                "DINNER": [
                    ("Low-fat paneer", 1),
                    ("Roti (whole wheat)", 1),
                    ("Bhindi masala", 1),
                    ("Whey protein", 1),
                ],
            },
            {
                "BREAKFAST": [
                    ("Oats porridge with milk", 1),
                    ("Whey protein", 1),
                    ("Banana", 1),
                ],
                "LUNCH": [
                    ("Steamed rice", 1),
                    ("Rajma", 1.5),
                    ("Cucumber raita", 1),
                    ("Cucumber and tomato salad", 1),
                ],
                "SNACK": [("Roasted chana", 1), ("Chai with milk and sugar", 1)],
                "DINNER": [
                    ("Soya chunks (dry weight)", 0.75),
                    ("Roti (whole wheat)", 2),
                    ("Lauki sabzi (plain)", 1),
                    ("Chaas, plain", 1),
                ],
            },
        ],
    ),
    (
        "Vegetarian muscle building",
        "VEG",
        "BUILD_MUSCLE",
        "Bigger plates around training, with a protein food in all four meals.",
        [
            {
                "BREAKFAST": [
                    ("Oats porridge with milk", 1.5),
                    ("Whey protein", 1),
                    ("Banana", 1),
                    ("Almonds", 1),
                ],
                "LUNCH": [("Rajma chawal", 1.5), ("Paneer", 1), ("Curd", 1)],
                "SNACK": [
                    ("Whole wheat bread", 1),
                    ("Peanut butter", 2),
                    ("Full cream milk", 1),
                ],
                "DINNER": [
                    ("Roti (whole wheat)", 3),
                    ("Soya chaap", 1.5),
                    ("Dal tadka", 1),
                ],
            },
            {
                "BREAKFAST": [("Paneer paratha", 2), ("Curd", 1)],
                "LUNCH": [("Steamed rice", 1.5), ("Chole", 1.5), ("Cucumber raita", 1)],
                "SNACK": [
                    ("Whey protein", 1),
                    ("Banana", 2),
                    ("Roasted peanuts", 1),
                ],
                "DINNER": [
                    ("Roti (whole wheat)", 3),
                    ("Palak paneer", 1.5),
                    ("Plain moong dal", 1),
                    ("Toned milk", 1),
                ],
            },
        ],
    ),
    (
        "Non-vegetarian fat loss",
        "NON_VEG",
        "LOSE_FAT",
        "Eggs, chicken and fish cooked with little oil, with dal and vegetables.",
        [
            {
                "BREAKFAST": [
                    ("Egg bhurji", 1),
                    ("Egg white", 2),
                    ("Roti (whole wheat)", 2),
                ],
                "LUNCH": [
                    ("Chicken curry", 1),
                    ("Steamed rice", 1),
                    ("Cucumber and tomato salad", 1),
                ],
                "SNACK": [
                    ("Greek yogurt, plain", 1.5),
                    ("Apple", 1),
                    ("Whey protein", 1),
                ],
                "DINNER": [
                    ("Grilled fish", 1.5),
                    ("Mixed vegetable sabzi", 1),
                    ("Roti (whole wheat)", 2),
                ],
            },
            {
                "BREAKFAST": [
                    ("Masala omelette", 1),
                    ("Whole wheat bread", 1),
                    ("Toned milk", 1),
                ],
                "LUNCH": [
                    ("Roti (whole wheat)", 2),
                    ("Grilled chicken breast", 1.5),
                    ("Dal tadka", 1),
                    ("Cucumber raita", 1),
                ],
                "SNACK": [("Roasted chana", 1), ("Guava", 1)],
                "DINNER": [
                    ("Steamed rice", 1),
                    ("Fish curry", 1),
                    ("Cucumber and tomato salad", 1),
                ],
            },
        ],
    ),
    (
        "Jain balanced",
        "JAIN",
        "BALANCED",
        "No onion, garlic or root vegetables. Protein comes from dal, paneer and soya.",
        [
            {
                "BREAKFAST": [("Moong dal chilla (plain)", 1.5), ("Curd", 1)],
                "LUNCH": [
                    ("Roti with ghee", 2),
                    ("Plain moong dal", 1.5),
                    ("Lauki sabzi (plain)", 1),
                    ("Low-fat paneer", 1),
                ],
                "SNACK": [
                    ("Roasted makhana", 1),
                    ("Chai with milk and sugar", 1),
                    ("Banana", 1),
                ],
                "DINNER": [
                    ("Moong dal khichdi with ghee", 1.5),
                    ("Chaas, plain", 1),
                    ("Cucumber and tomato salad", 1),
                ],
            },
            {
                "BREAKFAST": [("Idli", 1.5), ("Toned milk", 1), ("Almonds", 1)],
                "LUNCH": [
                    ("Jowar roti", 2),
                    ("Boiled kala chana", 1),
                    ("Cucumber raita", 1),
                    ("Paneer", 0.75),
                ],
                "SNACK": [
                    ("Roasted chana", 1),
                    ("Guava", 1),
                    ("Coconut water", 1),
                ],
                "DINNER": [
                    ("Roti (whole wheat)", 3),
                    ("Plain moong dal", 1.5),
                    ("Lauki sabzi (plain)", 1),
                    ("Soya chunks (dry weight)", 0.5),
                ],
            },
        ],
    ),
    (
        "Eggetarian everyday",
        "EGGETARIAN",
        "BALANCED",
        "Home food with eggs once or twice a day.",
        [
            {
                "BREAKFAST": [("Egg bhurji", 1), ("Roti (whole wheat)", 2)],
                "LUNCH": [
                    ("Steamed rice", 1),
                    ("Dal tadka", 1.5),
                    ("Aloo gobi", 1),
                    ("Curd", 1),
                ],
                "SNACK": [
                    ("Boiled egg", 2),
                    ("Apple", 1),
                    ("Chai with milk and sugar", 1),
                ],
                "DINNER": [
                    ("Roti (whole wheat)", 3),
                    ("Paneer bhurji", 1),
                    ("Cucumber and tomato salad", 1),
                ],
            },
            {
                "BREAKFAST": [("Poha", 1), ("Boiled egg", 2)],
                "LUNCH": [
                    ("Roti (whole wheat)", 3),
                    ("Chole", 1.5),
                    ("Cucumber raita", 1),
                ],
                "SNACK": [("Sprouted moong", 1.5), ("Banana", 1)],
                "DINNER": [
                    ("Veg pulao", 1.5),
                    ("Masala omelette", 1),
                    ("Curd", 1),
                ],
            },
        ],
    ),
    (
        "Vegan everyday",
        "VEGAN",
        "BALANCED",
        "No dairy: soya, tofu, beans and peanuts bring the protein. Ask a doctor or "
        "dietitian about vitamin B12.",
        [
            {
                "BREAKFAST": [("Poha", 1), ("Roasted peanuts", 1)],
                "LUNCH": [
                    ("Steamed rice", 1),
                    ("Rajma", 1.5),
                    ("Cucumber and tomato salad", 1),
                ],
                "SNACK": [("Roasted chana", 1), ("Banana", 1)],
                "DINNER": [
                    ("Roti (whole wheat)", 3),
                    ("Soya chunks (dry weight)", 1),
                    ("Aloo gobi", 1),
                    ("Tofu", 1),
                ],
            },
            {
                "BREAKFAST": [
                    ("Upma", 1),
                    ("Whole wheat bread", 1),
                    ("Peanut butter", 1),
                    ("Coconut water", 1),
                ],
                "LUNCH": [
                    ("Roti (whole wheat)", 3),
                    ("Chole", 1.5),
                    ("Cucumber and tomato salad", 1),
                ],
                "SNACK": [("Sprouted moong", 1.5), ("Guava", 1)],
                "DINNER": [("Steamed rice", 1.5), ("Sambar", 1.5), ("Tofu", 1)],
            },
        ],
    ),
]

PLAN_OF_GOAL = {
    "LOSE_FAT": "Vegetarian fat loss",
    "BUILD_MUSCLE": "Vegetarian muscle building",
    "GAIN_STRENGTH": "Vegetarian muscle building",
    "GET_FIT": "Eggetarian everyday",
}


def load_foods() -> dict[str, Food]:
    """Add the foods of foods.json that are missing. Staff edits stay as they are."""
    rows = json.loads(FOODS_FILE.read_text(encoding="utf-8"))
    present = set(Food.objects.values_list("name", flat=True))
    Food.objects.bulk_create(Food(**row) for row in rows if row["name"] not in present)
    return {food.name: food for food in Food.objects.all()}


def load_recipes() -> dict[str, Recipe]:
    for title, calories, protein, minutes, ingredients, steps in RECIPES:
        if not Recipe.objects.filter(title=title).exists():
            Recipe.objects.create(
                title=title,
                slug=generate_unique_slug(Recipe, title),
                calories=calories,
                protein_g=protein,
                prep_minutes=minutes,
                ingredients=ingredients,
                steps=steps,
            )
    return {recipe.title: recipe for recipe in Recipe.objects.all()}


def load_plans(foods, recipes, author) -> None:
    """Meal plans whose calories are the average of their own days."""
    for title, diet, goal, description, days in PLANS:
        if MealPlan.objects.filter(title=title).exists():
            continue
        items = [
            MealPlanItem(
                day=number,
                meal=meal,
                food=foods[name],
                quantity=quantity,
                recipe=recipes.get(RECIPE_OF_FOOD.get(name)),
            )
            for number, day in enumerate(days, start=1)
            for meal, picks in day.items()
            for name, quantity in picks
        ]
        total = sum(item.food.macros_for(item.quantity)["calories"] for item in items)
        plan = MealPlan.objects.create(
            title=title,
            slug=generate_unique_slug(MealPlan, title),
            diet_type=diet,
            goal=goal,
            description=description,
            calories=round(total / len(days) / 50) * 50,
            author=author,
            is_published=True,
        )
        for item in items:
            item.meal_plan = plan
        MealPlanItem.objects.bulk_create(items)


def load_diary(member, foods, days: int, rng: Random) -> None:
    """Food and water for the last days: a plan for the member's goal, cut to size."""
    if member.food_logs.exists():
        return
    title = PLAN_OF_GOAL.get(member.goal, "Vegetarian fat loss")
    menus = next(plan[4] for plan in PLANS if plan[0] == title)
    target = NutritionTarget.objects.filter(member=member).first()
    plan_calories = MealPlan.objects.get(title=title).calories
    share = target.calories / plan_calories if target else 1

    def servings(quantity):
        """Bigger portions follow the target in half servings, single ones stay."""
        return max(1, round(quantity * share * 2) / 2) if quantity > 1 else quantity

    today = timezone.localdate()
    logs, water = [], []
    for back in range(days):
        day = today - timedelta(days=back)
        menu = menus[back % len(menus)]
        for meal, picks in menu.items():
            # Today is still going on, and now and then a snack is not logged.
            if (back == 0 and meal in ("SNACK", "DINNER")) or (
                meal == "SNACK" and rng.random() < 0.25
            ):
                continue
            logs += [
                FoodLog(
                    member=member,
                    date=day,
                    meal=meal,
                    food=foods[name],
                    quantity=servings(quantity),
                )
                for name, quantity in picks
            ]
        ml = 1000 if back == 0 else rng.randrange(1750, 3500, 250)
        water.append(WaterLog(member=member, date=day, ml=ml))
    FoodLog.objects.bulk_create(logs)
    WaterLog.objects.bulk_create(water, ignore_conflicts=True)


def load(ctx):
    rng = Random(7)
    foods = load_foods()
    load_plans(foods, load_recipes(), ctx.trainers[0].user)
    for member in ctx.members:
        if not NutritionTarget.objects.filter(member=member).exists():
            NutritionTarget(member=member).recalculate()
    for member, days in zip(ctx.members, (14, 5, 5), strict=False):
        load_diary(member, foods, days, rng)
