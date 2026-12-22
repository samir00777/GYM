"""Fitness calculators: the list of tools, running one, and saving results."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from django import forms as django_forms

from . import calculators as calc
from . import forms
from .models import SavedCalculation


def run_bmi(data: dict) -> dict:
    bmi = calc.calc_bmi(data["height_cm"], data["weight_kg"])
    square = (float(data["height_cm"]) / 100) ** 2
    return {
        "bmi": bmi,
        "category": calc.bmi_category(bmi),
        "asian_category": calc.bmi_category(bmi, asian=True),
        "healthy_low_kg": round(18.5 * square, 1),
        "healthy_high_kg": round(24.9 * square, 1),
    }


def run_calories(data: dict) -> dict:
    bmr = calc.calc_bmr(
        data["age"], data["gender"], data["height_cm"], data["weight_kg"]
    )
    tdee = calc.calc_tdee(bmr, data["activity"])
    target = calc.calorie_target(tdee, data["goal"], data["gender"])
    macros = calc.calc_macros(target, data["goal"])
    del macros["protein_foods"]
    return {"bmr": bmr, "tdee": tdee, "difference": target - tdee, **macros}


def run_one_rep_max(data: dict) -> dict:
    best = calc.calc_one_rep_max(data["weight_kg"], data["reps"])
    return {"one_rep_max": best, "table": calc.rep_table(best)}


def run_body_fat(data: dict) -> dict:
    percent = calc.calc_body_fat_navy(
        data["gender"],
        data["height_cm"],
        data["neck_cm"],
        data["waist_cm"],
        data.get("hips_cm") or 0,
    )
    return {"body_fat": percent}


def run_macros(data: dict) -> dict:
    return calc.calc_macros(data["calories"], data["goal"], data["diet_type"])


def run_heart_rate(data: dict) -> dict:
    return calc.calc_heart_rate_zones(data["age"], data["resting_hr"])


def run_water(data: dict) -> dict:
    ml = calc.calc_water_intake(data["weight_kg"], data["activity_minutes"])
    return {"ml": ml, "glasses": round(ml / 250)}


@dataclass(frozen=True)
class Calculator:
    slug: str
    title: str
    text: str
    form_class: type[django_forms.Form]
    run: Callable[[dict], dict]
    # Where the headline number of a saved result sits, and how it reads.
    headline: Callable[[dict], str]
    note: str


CALCULATORS = {
    tool.slug: tool
    for tool in [
        Calculator(
            "calories",
            "Daily calories",
            "How much you burn in a day, and how much to eat for your goal.",
            forms.CalorieForm,
            run_calories,
            lambda result: f"{result['calories']} kcal a day",
            "Mifflin-St Jeor formula times an activity factor. Real needs differ by "
            "10% or more, so check your weight for two weeks and adjust.",
        ),
        Calculator(
            "macros",
            "Macros",
            "Protein, carbs and fat in grams for a number of calories.",
            forms.MacroForm,
            run_macros,
            lambda result: f"{result['protein_g']} g protein at "
            f"{result['calories']} kcal",
            "A common split for each goal. Kidney disease, diabetes and pregnancy need "
            "a plan from a doctor or dietitian.",
        ),
        Calculator(
            "bmi",
            "BMI",
            "Your weight compared with your height.",
            forms.BMIForm,
            run_bmi,
            lambda result: f"BMI {result['bmi']}",
            "For adults. BMI cannot tell muscle from fat, so strong people can score "
            "high. It does not suit pregnancy or anyone under 18.",
        ),
        Calculator(
            "body-fat",
            "Body fat",
            "An estimate from a tape measure, with the US Navy method.",
            forms.BodyFatForm,
            run_body_fat,
            lambda result: f"{result['body_fat']}% body fat",
            "A tape estimate can be 3 to 4 points off. Measure the same way each time "
            "and watch the change.",
        ),
        Calculator(
            "one-rep-max",
            "One-rep max",
            "Your heaviest single lift, worked out from a set of several reps.",
            forms.OneRepMaxForm,
            run_one_rep_max,
            lambda result: f"{result['one_rep_max']} kg for one rep",
            "Epley formula. It is closest for sets of 10 reps or fewer. Use a spotter "
            "when you test a heavy lift.",
        ),
        Calculator(
            "heart-rate",
            "Heart-rate zones",
            "Five training zones from your age and resting heart rate.",
            forms.HeartRateZoneForm,
            run_heart_rate,
            lambda result: f"Highest heart rate about {result['max_hr']}",
            "Karvonen formula with 220 minus age, which can be 10 beats off or more. "
            "Heart medicine changes these numbers: ask your doctor.",
        ),
        Calculator(
            "water",
            "Water",
            "How much to drink in a day, with your training counted in.",
            forms.WaterIntakeForm,
            run_water,
            lambda result: f"{result['ml']} ml a day",
            "35 ml per kg, plus 12 ml per minute of exercise. Drink more in hot weather. "
            "With heart or kidney disease, follow your doctor's limit.",
        ),
    ]
}


def initial_from_profile(user) -> dict:
    """What the forms can already know about a logged-in member."""
    if not user.is_authenticated:
        return {}
    known = {"age": user.age(), "gender": user.gender or None}
    if user.is_member():
        profile = user.member_profile
        known |= {
            "height_cm": profile.height_cm,
            "weight_kg": profile.weight_kg,
            "goal": {"GET_FIT": "BALANCED", "GAIN_STRENGTH": "BUILD_MUSCLE"}.get(
                profile.goal, profile.goal
            ),
        }
        target = getattr(profile, "nutrition_target", None)
        if target:
            known["calories"] = target.calories
    return {name: value for name, value in known.items() if value is not None}


def save_calculation(user, tool: Calculator, data: dict) -> SavedCalculation:
    """Work the result out again from checked inputs and keep it."""
    inputs = {
        name: float(value) if isinstance(value, Decimal) else value
        for name, value in data.items()
    }
    return SavedCalculation.objects.create(
        user=user, calculator=tool.slug, inputs=inputs, result=tool.run(data)
    )


def set_targets_from_calories(member, result: dict):
    """Use a calorie result as the member's daily food targets."""
    from apps.nutrition.services import set_targets

    return set_targets(
        member,
        {name: result[name] for name in ("calories", "protein_g", "carbs_g", "fat_g")},
    )


def saved_results(user, slug: str | None = None, limit: int = 6) -> list[dict]:
    """The user's newest results with a readable headline."""
    if not user.is_authenticated:
        return []
    saved = SavedCalculation.objects.filter(user=user, calculator__in=CALCULATORS)
    if slug:
        saved = saved.filter(calculator=slug)
    return [
        {
            "pk": item.pk,
            "tool": CALCULATORS[item.calculator],
            "headline": CALCULATORS[item.calculator].headline(item.result),
            "created_at": item.created_at,
        }
        for item in saved[:limit]
    ]
