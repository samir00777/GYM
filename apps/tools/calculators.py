"""Fitness formulas as pure functions. Metric units everywhere.

Sources: Mifflin and St Jeor 1990 (BMR), Epley 1985 (one-rep max), Hodgdon and Beckett
1984 with the Siri equation (US Navy body fat, metric), Karvonen (heart-rate reserve).
"""

import math

ACTIVITY_FACTORS = {
    "SEDENTARY": 1.2,
    "LIGHT": 1.375,
    "MODERATE": 1.55,
    "ACTIVE": 1.725,
    "VERY_ACTIVE": 1.9,
}

# Calories added to the daily need for a goal.
GOAL_CALORIES = {"LOSE_FAT": -500, "BALANCED": 0, "BUILD_MUSCLE": 300}
CALORIE_FLOOR = {"F": 1200, "M": 1500, "O": 1500}

# Share of calories from protein, carbohydrate and fat.
MACRO_SPLITS = {
    "LOSE_FAT": (0.30, 0.40, 0.30),
    "BALANCED": (0.20, 0.50, 0.30),
    "BUILD_MUSCLE": (0.25, 0.50, 0.25),
}

PROTEIN_FOODS = {
    "NON_VEG": ["chicken breast", "fish", "eggs", "curd", "dal"],
    "EGGETARIAN": ["eggs", "paneer", "curd", "soya chunks", "dal"],
    "VEG": ["paneer", "curd", "soya chunks", "rajma", "dal"],
    "VEGAN": ["soya chunks", "tofu", "rajma", "chana", "peanuts"],
    "JAIN": ["paneer", "curd", "soya chunks", "moong dal", "chana"],
}

ZONE_NAMES = ["Very light", "Light", "Moderate", "Hard", "Maximum"]


def calc_bmi(height_cm: float, weight_kg: float) -> float:
    """Weight in kg divided by the square of the height in metres."""
    metres = float(height_cm) / 100
    return round(float(weight_kg) / metres**2, 1)


def bmi_category(bmi: float, asian: bool = False) -> str:
    """WHO adult category; asian=True uses the lower WHO Asia-Pacific limits."""
    overweight, obese = (23, 25) if asian else (25, 30)
    if bmi < 18.5:
        return "Underweight"
    if bmi < overweight:
        return "Normal"
    return "Overweight" if bmi < obese else "Obese"


def calc_bmr(age: int, gender: str, height_cm: float, weight_kg: float) -> int:
    """Calories used at rest (Mifflin-St Jeor). "O" takes the middle of M and F."""
    constant = {"M": 5, "F": -161}.get(gender, -78)
    return round(10 * float(weight_kg) + 6.25 * float(height_cm) - 5 * age + constant)


def calc_tdee(bmr: float, activity: str) -> int:
    """Calories used in a whole day: BMR times the activity factor."""
    return round(bmr * ACTIVITY_FACTORS[activity])


def calorie_target(tdee: int, goal: str, gender: str) -> int:
    """Daily calories for a goal. A deficit never goes below a safe floor."""
    target = tdee + GOAL_CALORIES[goal]
    if goal == "LOSE_FAT":
        target = max(target, min(tdee, CALORIE_FLOOR.get(gender, 1500)))
    return target


def calc_one_rep_max(weight_kg: float, reps: int) -> float:
    """Heaviest single lift (Epley): weight x (1 + reps / 30). One rep is the max."""
    weight = float(weight_kg)
    return round(weight if reps == 1 else weight * (1 + reps / 30), 1)


def rep_table(one_rep_max: float) -> list[dict]:
    """Weight to expect for common rep counts, from the same formula turned round."""
    return [
        {"reps": reps, "weight": round(one_rep_max / (1 + reps / 30), 1)}
        for reps in (3, 5, 8, 10, 12)
    ]


def calc_body_fat_navy(
    gender: str, height_cm: float, neck_cm: float, waist_cm: float, hips_cm: float = 0
) -> float:
    """Body fat percent (US Navy, centimetres). Hips count for women only."""
    height, neck, waist = float(height_cm), float(neck_cm), float(waist_cm)
    if gender == "F":
        girth = waist + float(hips_cm or 0) - neck
        density = 1.29579 - 0.35004 * math.log10(girth) + 0.22100 * math.log10(height)
    else:
        girth = waist - neck
        density = 1.0324 - 0.19077 * math.log10(girth) + 0.15456 * math.log10(height)
    return round(495 / density - 450, 1)


def calc_macros(calories: int, goal: str, diet_type: str = "VEG") -> dict:
    """Grams of protein, carbohydrate and fat, and foods that bring the protein.

    The grams depend on the goal only; diet_type picks the foods.
    """
    protein, carbs, fat = MACRO_SPLITS[goal]
    return {
        "calories": calories,
        "protein_g": round(calories * protein / 4),
        "carbs_g": round(calories * carbs / 4),
        "fat_g": round(calories * fat / 9),
        "protein_foods": PROTEIN_FOODS[diet_type],
    }


def calc_heart_rate_zones(age: int, resting_hr: int) -> dict:
    """Five training zones (Karvonen): resting + share x (max - resting).

    The highest heart rate is estimated as 220 minus age.
    """
    highest = 220 - age
    reserve = highest - resting_hr
    return {
        "max_hr": highest,
        "zones": [
            {
                "number": number,
                "name": name,
                "low": round(resting_hr + reserve * (40 + 10 * number) / 100),
                "high": round(resting_hr + reserve * (50 + 10 * number) / 100),
            }
            for number, name in enumerate(ZONE_NAMES, start=1)
        ],
    }


def calc_water_intake(weight_kg: float, activity_minutes: int = 0) -> int:
    """Millilitres a day: 35 ml per kg, plus 12 ml per minute of exercise."""
    return round((float(weight_kg) * 35 + activity_minutes * 12) / 50) * 50
