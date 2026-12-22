"""Food diary, targets, meal photos and the assistant: business logic."""

import re
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import DietType, Food, FoodLog, Meal, NutritionTarget, WaterLog

MACROS = ("protein_g", "carbs_g", "fat_g", "fibre_g")
MAX_WATER_ML = 10000

# Diary and totals


def daily_totals(member, day) -> dict:
    """Calories and macros of everything the member logged on a day."""
    return sum_logs(
        FoodLog.objects.filter(member=member, date=day).select_related("food")
    )


def sum_logs(logs) -> dict:
    totals = {"calories": 0, **dict.fromkeys(MACROS, Decimal("0.0"))}
    for log in logs:
        for name, value in log.food.macros_for(log.quantity).items():
            totals[name] += value
    return totals


def diary_meals(member, day) -> list[dict]:
    """The four meals of a day, each with its logs and calories."""
    logs = list(FoodLog.objects.filter(member=member, date=day).select_related("food"))
    meals = []
    for value, label in Meal.choices:
        own = [
            {"log": log, **log.food.macros_for(log.quantity)}
            for log in logs
            if log.meal == value
        ]
        meals.append(
            {
                "value": value,
                "label": label,
                "items": own,
                "calories": sum(item["calories"] for item in own),
            }
        )
    return meals


def recent_foods(member, limit: int = 8) -> list[FoodLog]:
    """The newest log of each food the member ate lately, for adding it again."""
    newest = {}
    logs = (
        FoodLog.objects.filter(member=member)
        .select_related("food")
        .order_by("-date", "-created_at")[:100]
    )
    for log in logs:
        newest.setdefault(log.food_id, log)
        if len(newest) == limit:
            break
    return list(newest.values())


def default_meal() -> str:
    """The meal people usually log at this time of day."""
    hour = timezone.localtime().hour
    if hour < 11:
        return Meal.BREAKFAST
    if hour < 16:
        return Meal.LUNCH
    return Meal.SNACK if hour < 19 else Meal.DINNER


@transaction.atomic
def add_water(member, day, ml: int) -> WaterLog:
    """Add (or with a negative number take away) water, from 0 to 10 litres a day."""
    WaterLog.objects.get_or_create(member=member, date=day)
    log = WaterLog.objects.select_for_update().get(member=member, date=day)
    log.ml = max(0, min(MAX_WATER_ML, log.ml + ml))
    log.save(update_fields=["ml", "updated_at"])
    return log


# Targets

GOAL_OF_MEMBER = {
    "LOSE_FAT": "LOSE_FAT",
    "BUILD_MUSCLE": "BUILD_MUSCLE",
    "GAIN_STRENGTH": "BUILD_MUSCLE",
    "GET_FIT": "BALANCED",
}
ACTIVITY_OF_LEVEL = {"BEGINNER": "LIGHT"}


def missing_for_targets(member) -> list[str]:
    """What the profile still lacks before targets can be worked out."""
    known = {
        "height": member.height_cm,
        "weight": member.weight_kg,
        "date of birth": member.user.date_of_birth,
        "gender": member.user.gender,
    }
    return [name for name, value in known.items() if not value]


def macro_targets_for_goal(member) -> dict | None:
    """Daily targets from the member's body and goal, or None if data is missing.

    Mifflin-St Jeor times an activity factor: light for beginners, moderate for the
    rest. Members under 18 or already underweight never get a weight-loss target.
    """
    from apps.tools import calculators as calc

    if missing_for_targets(member):
        return None
    user = member.user
    goal = GOAL_OF_MEMBER.get(member.goal, "BALANCED")
    underweight = calc.calc_bmi(member.height_cm, member.weight_kg) < 18.5
    if goal == "LOSE_FAT" and (user.age() < 18 or underweight):
        goal = "BALANCED"
    bmr = calc.calc_bmr(user.age(), user.gender, member.height_cm, member.weight_kg)
    tdee = calc.calc_tdee(
        bmr, ACTIVITY_OF_LEVEL.get(member.experience_level, "MODERATE")
    )
    calories = calc.calorie_target(tdee, goal, user.gender)
    macros = calc.calc_macros(calories, goal)
    return {
        "calories": calories,
        "protein_g": macros["protein_g"],
        "carbs_g": macros["carbs_g"],
        "fat_g": macros["fat_g"],
        "water_ml": calc.calc_water_intake(member.weight_kg),
    }


def get_targets(member) -> NutritionTarget | None:
    """The saved targets, else unsaved ones from the profile, else None."""
    saved = NutritionTarget.objects.filter(member=member).first()
    if saved:
        return saved
    worked_out = macro_targets_for_goal(member)
    return NutritionTarget(member=member, **worked_out) if worked_out else None


def set_targets(member, values: dict) -> NutritionTarget:
    """Save daily targets. Fields that are not given keep their value."""
    return NutritionTarget.objects.update_or_create(member=member, defaults=values)[0]


# Meal photos


def meal_photo_provider(photo) -> list[dict] | None:
    """Plug a photo service in here.

    Take the uploaded image and return what is on the plate, best guess first:
    [{"name": "Dal tadka", "quantity": 1}, ...]. Return [] when nothing is recognised.
    No service is connected, so this returns None. Do not store the photo.
    """
    return None


def estimate_meal_from_photo(photo) -> list[dict] | None:
    """Foods from our own list that match a meal photo: [{"food", "quantity"}, ...].

    None means that estimates are switched off or no service is connected. The photo
    is only passed on, never saved.
    """
    if not settings.AI_MEAL_PHOTO_ENABLED:
        return None
    guesses = meal_photo_provider(photo)
    if guesses is None:
        return None
    found = []
    for guess in guesses:
        foods = Food.objects.filter(name__icontains=guess["name"])
        food = foods.filter(name__iexact=guess["name"]).first() or foods.first()
        if food:
            found.append({"food": food, "quantity": guess.get("quantity", 1)})
    return found


# Assistant

ASK_A_DOCTOR = (
    "That is a medical question, and I can only give general food tips. Please ask a "
    "doctor or a registered dietitian before you change what you eat."
)
MEDICAL = re.compile(
    r"\b(diabet\w*|sugar level|insulin|thyroid|pcos|pcod|kidney\w*|liver|heart|"
    r"cholesterol|blood pressure|bp|hypertension|pregnan\w*|breast ?feed\w*|"
    r"cancer|anaemi\w*|anemi\w*|allerg\w*|coeliac|celiac|ibs|ulcer\w*|acidity|"
    r"gastri\w*|uric|gout|medicin\w*|medication\w*|tablet\w*|steroid\w*|disease|"
    r"disorder|anorexi\w*|bulimi\w*|vomit\w*|dizz\w*|faint\w*|sick|fever|"
    r"chest pain|doctor|deficien\w*)\b"
)
RISKY = re.compile(
    r"\b(starv\w*|crash diet|stop eating|eat nothing|not eating|skip(ping)? (all )?meals|"
    r"laxative\w*|purg\w*|water fast\w*|detox|"
    r"(on|only|just|eat|eating) [1-9]\d{2} ?(kcal|cal|calories))\b(?! less)"
)
NUMBERS = re.compile(r"\b(calorie\w*|kcal|macros?|how (much|many)|nutrition)\b")
TOPICS = [
    (
        "pre_workout",
        r"\b(pre|before)[ -]?(the |my |a )?(workout|gym|training|exercise)",
    ),
    (
        "post_workout",
        r"\b(post|after)[ -]?(the |my |a )?(workout|gym|training|exercise)",
    ),
    ("water", r"\b(water|hydrat\w*|thirst\w*|paani|pani)\b(?! ?puri)"),
    (
        "fat_loss",
        r"\b(los(e|ing)|loss|cut(ting)?|slim|reduce|belly|leaner?|deficit|"
        r"burn(ing)? fat)\b",
    ),
    ("muscle_gain", r"\b(muscles?|gain\w*|bulk\w*|surplus|bigger)\b"),
    ("protein", r"\bprotein\w*\b"),
    ("carbs", r"\b(carbs?|carbohydrates?|rice|roti|bread)\b"),
    ("fibre", r"\b(fibre|fiber|constipat\w*)\b"),
    ("fat", r"\b(fats?|oil|ghee|butter)\b"),
    (
        "today",
        r"\b(today|left|remaining|so far|target\w*|calorie\w*|kcal|macros?|"
        r"(what|should i) (can i |to |should i )?eat|next meal)\b",
    ),
]
DIETS = [
    (DietType.JAIN, r"\bjain\b"),
    (DietType.VEGAN, r"\bvegan\b"),
    (DietType.NON_VEG, r"\bnon[ -]?veg\w*\b|\b(chicken|fish|mutton|meat)\b"),
    (DietType.EGGETARIAN, r"\begg\w*\b"),
    (DietType.VEG, r"\bveg(etarian)?\b"),
]
# Words in food names that say little about which food is meant.
VAGUE_WORDS = set(
    "with and plain boiled grilled roasted whole wheat dry weight curry masala "
    "protein water sugar fat low cream full green vegetable mixed veg".split()
)
DAIRY_OR_WHEY = re.compile(
    r"paneer|curd|yogurt|whey|milk|lassi|chaas|raita|ghee|kheer|butter|makhani|kadhi",
    re.IGNORECASE,
)


def nutrition_ai_provider(member, question: str) -> str | None:
    """Plug an AI service in here; it is asked first when AI_NUTRITION_ENABLED is on.

    Return the answer as plain text, or None to use the written rules below. Medical
    questions never get this far. No service is connected, so this returns None.
    """
    return None


def answer_nutrition_question(member, question: str) -> str:
    """Plain-text answer from fixed rules, the member's targets and today's diary.

    Paragraphs are separated by an empty line. Medical and risky questions are sent to
    a doctor, and a question no rule covers gets an honest "I do not know".
    """
    text = question.lower()
    if MEDICAL.search(text):
        return ASK_A_DOCTOR
    if RISKY.search(text):
        return (
            "I cannot help with eating very little. It costs muscle and can harm your "
            "health. If you want to lose weight quickly, or eating worries you, please "
            "talk to a doctor or a registered dietitian."
        )
    if settings.AI_NUTRITION_ENABLED:
        answer = nutrition_ai_provider(member, question)
        if answer:
            return answer

    foods = foods_in_question(text)
    if foods and NUMBERS.search(text):
        return describe_foods(foods)
    diet = next((diet for diet, rule in DIETS if re.search(rule, text)), None)
    topic = next((name for name, rule in TOPICS if re.search(rule, text)), None)
    if topic:
        return ANSWERS[topic](member, diet)
    if foods:
        return describe_foods(foods)
    if diet:
        return answer_diet(member, diet)
    return (
        "I do not know the answer to that.\n\n"
        "I can help with protein, carbs, fat, fibre, water, losing fat, building "
        "muscle, food before and after training, vegetarian, vegan and Jain food, what "
        "is left of your targets today, and the numbers of foods in our list. For "
        "anything else, ask your trainer."
    )


def foods_in_question(text: str) -> list[Food]:
    """Up to 4 foods the question names, in English or Hindi, best match first."""
    words = set(re.findall(r"[a-z]{3,}", text))
    words |= {word[:-1] for word in words if word.endswith("s")}
    matches = []
    for food in Food.objects.all():
        names = set(re.findall(r"[a-z]{3,}", food.name.lower()))
        names |= {name[:-1] for name in names if name.endswith("s")}
        shared = names & words
        in_hindi = bool(food.name_hi) and food.name_hi in text
        if in_hindi or shared - VAGUE_WORDS:
            matches.append((-len(shared) - 5 * in_hindi, len(names), food.name, food))
    matches.sort(key=lambda match: match[:3])
    return [match[3] for match in matches[:4]]


def describe_foods(foods: list[Food]) -> str:
    lines = [
        f"{food.name}, {food.serving_size.normalize():f} {food.serving_unit}: about "
        f"{food.calories} kcal, {food.protein_g} g protein, {food.carbs_g} g carbs, "
        f"{food.fat_g} g fat."
        for food in foods
    ]
    return (
        "\n".join(lines) + "\n\nThese are typical values. Yours depend on the recipe."
    )


def protein_foods(diet: str | None) -> str:
    """The foods of our list with the most protein per serving, for a diet."""
    foods = Food.objects.order_by("-protein_g", "name")
    if diet == DietType.JAIN:
        foods = foods.filter(is_jain=True)
    elif diet == DietType.EGGETARIAN:
        foods = foods.filter(is_veg=True) | foods.filter(name__icontains="egg")
    elif diet in (DietType.VEG, DietType.VEGAN, None):
        foods = foods.filter(is_veg=True)
    chosen = [
        food
        for food in foods
        if diet != DietType.VEGAN or not DAIRY_OR_WHEY.search(food.name)
    ][:5]
    return "; ".join(
        f"{food.name} ({food.serving_size.normalize():f} {food.serving_unit}) "
        f"{food.protein_g} g"
        for food in chosen
    )


def progress_line(member, field: str, name: str, unit: str = "g") -> str:
    """'Your target is 120 g protein. Today you logged 45 g, so 75 g is left.'"""
    target = get_targets(member)
    eaten = round(daily_totals(member, timezone.localdate())[field])
    if target is None:
        return (
            f"Today you logged {eaten} {unit} {name}. You have no targets yet: open "
            "Targets to set them."
        )
    goal = getattr(target, field)
    left = goal - eaten
    rest = f"so {left} {unit} is left" if left > 0 else "so you have reached it"
    return (
        f"Your target is {goal} {unit} {name} a day. "
        f"Today you logged {eaten} {unit}, {rest}."
    )


def answer_protein(member, diet) -> str:
    return (
        f"{progress_line(member, 'protein_g', 'protein')}\n\n"
        "Spread it over 3 or 4 meals, and start each meal with the protein food.\n\n"
        f"Protein per serving: {protein_foods(diet)}."
    )


def answer_carbs(member, diet) -> str:
    return (
        f"{progress_line(member, 'carbs_g', 'carbs')}\n\n"
        "Rice and roti are fine. Eat most of them around your training, and pick whole "
        "grains, dal and fruit when you can, because they keep you full for longer."
    )


def answer_fat(member, diet) -> str:
    return (
        f"{progress_line(member, 'fat_g', 'fat')}\n\n"
        "Oil and ghee add up fast: one teaspoon of ghee is about 45 kcal. Measure the "
        "oil you cook with, and take fat from nuts, seeds, curd and paneer as well."
    )


def answer_fibre(member, diet) -> str:
    eaten = daily_totals(member, timezone.localdate())["fibre_g"]
    return (
        f"Today you logged {eaten} g fibre. Around 25 to 35 g a day suits most "
        "adults.\n\n"
        "Good sources are rajma, chole, chana, whole dal, guava, oats, daliya and "
        "vegetables. Add them slowly and drink enough water."
    )


def answer_water(member, diet) -> str:
    target = get_targets(member)
    log = WaterLog.objects.filter(member=member, date=timezone.localdate()).first()
    drunk = log.ml if log else 0
    goal = f"Your target is {target.water_ml} ml a day. " if target else ""
    return (
        f"{goal}Today you logged {drunk} ml.\n\n"
        "Drink a glass with each meal and sip while you train. You need more on hot "
        "days and after a sweaty session. Pale yellow urine is a good sign."
    )


def answer_fat_loss(member, diet) -> str:
    return (
        f"{progress_line(member, 'calories', 'energy', 'kcal')}\n\n"
        "To lose fat, eat a little less than you burn: around 500 kcal a day less is "
        "plenty for most people. Keep protein high, fill half your plate with "
        "vegetables, measure the oil, and keep lifting so that you hold on to muscle. "
        "Losing about half a kilo a week is a steady pace.\n\n"
        f"Protein per serving: {protein_foods(diet)}."
    )


def answer_muscle_gain(member, diet) -> str:
    return (
        f"{progress_line(member, 'protein_g', 'protein')}\n\n"
        "To build muscle, eat a little more than you burn, around 300 kcal a day, get "
        "protein in every meal, and train each muscle about twice a week with weights "
        "that go up over time. Sleep matters as much as the food.\n\n"
        f"Protein per serving: {protein_foods(diet)}."
    )


def answer_pre_workout(member, diet) -> str:
    return (
        "Eat a normal meal 2 to 3 hours before training, for example roti with dal, or "
        "rice with curd. If you train sooner, take something small and easy 30 to 60 "
        "minutes before: a banana, a slice of bread with peanut butter, or a bowl of "
        "poha. Keep that snack low in fat and fibre, so it does not sit heavy.\n\n"
        "Early in the morning, a banana or nothing at all is fine if you feel good."
    )


def answer_post_workout(member, diet) -> str:
    return (
        "Have a meal with 20 to 40 g protein and some carbs within about 2 hours. There "
        "is no need to rush in the first minutes, your total for the day counts more."
        f"\n\nProtein per serving: {protein_foods(diet)}.\n\n"
        f"{progress_line(member, 'protein_g', 'protein')}"
    )


def answer_today(member, diet) -> str:
    target = get_targets(member)
    totals = daily_totals(member, timezone.localdate())
    if target is None:
        return (
            f"Today you logged {totals['calories']} kcal and {totals['protein_g']} g "
            "protein. Open Targets to set your daily numbers, then I can tell you what "
            "is left."
        )
    lines = [
        progress_line(member, "calories", "energy", "kcal"),
        progress_line(member, "protein_g", "protein"),
    ]
    if target.protein_g - totals["protein_g"] > 20:
        lines.append(
            "Make protein the main part of your next meal. Per serving: "
            f"{protein_foods(diet)}."
        )
    return "\n\n".join(lines)


def answer_diet(member, diet) -> str:
    tips = {
        DietType.JAIN: "Food without onion, garlic, root vegetables, eggs or meat can "
        "cover your protein: use paneer, curd, milk, moong dal, chana and soya. "
        "Filter the food list or the meal plans by Jain.",
        DietType.VEGAN: "Without dairy, build meals on soya, tofu, dal, rajma, chana "
        "and peanuts. Vegans need vitamin B12 from fortified food or a supplement: ask "
        "a doctor or dietitian about it.",
        DietType.VEG: "Combine dal or beans with rice or roti during the day, and add "
        "paneer, curd, milk or soya to reach your protein.",
        DietType.EGGETARIAN: "Two eggs bring about 13 g protein. Add dal, paneer, curd "
        "or soya for the rest.",
        DietType.NON_VEG: "Chicken breast, fish and eggs give a lot of protein for few "
        "calories. Grill or cook them with little oil, and still eat dal and "
        "vegetables for fibre.",
    }
    return (
        f"{tips[diet]}\n\nProtein per serving: {protein_foods(diet)}.\n\n"
        f"{progress_line(member, 'protein_g', 'protein')}"
    )


ANSWERS = {
    "pre_workout": answer_pre_workout,
    "post_workout": answer_post_workout,
    "water": answer_water,
    "fat_loss": answer_fat_loss,
    "muscle_gain": answer_muscle_gain,
    "protein": answer_protein,
    "carbs": answer_carbs,
    "fat": answer_fat,
    "fibre": answer_fibre,
    "today": answer_today,
}
