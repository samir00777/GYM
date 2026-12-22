"""Fitness calculators: forms. Everybody may use them, so limits are plain and wide."""

from django import forms
from django.core.exceptions import ValidationError

from .calculators import calc_bmi, calc_body_fat_navy

GENDERS = [("F", "Female"), ("M", "Male")]
GOALS = [
    ("LOSE_FAT", "Lose fat"),
    ("BALANCED", "Stay at this weight"),
    ("BUILD_MUSCLE", "Build muscle"),
]
DIETS = [
    ("VEG", "Vegetarian"),
    ("NON_VEG", "Non-vegetarian"),
    ("EGGETARIAN", "Eggetarian"),
    ("VEGAN", "Vegan"),
    ("JAIN", "Jain"),
]
ACTIVITIES = [
    ("SEDENTARY", "Little or no exercise"),
    ("LIGHT", "Exercise 1 to 3 days a week"),
    ("MODERATE", "Exercise 3 to 5 days a week"),
    ("ACTIVE", "Hard exercise 6 to 7 days a week"),
    ("VERY_ACTIVE", "Physical job and hard training"),
]


def number(label, low, high, *, step="0.1", **kwargs):
    return forms.DecimalField(
        label=label,
        min_value=low,
        max_value=high,
        max_digits=6,
        decimal_places=1,
        widget=forms.NumberInput(attrs={"step": step, "inputmode": "decimal"}),
        **kwargs,
    )


def height_field():
    return number("Height (cm)", 100, 250)


def weight_field(label="Weight (kg)"):
    return number(label, 25, 350)


class BMIForm(forms.Form):
    height_cm = height_field()
    weight_kg = weight_field()

    def clean(self):
        cleaned = super().clean()
        height, weight = cleaned.get("height_cm"), cleaned.get("weight_kg")
        if height and weight and not 10 <= calc_bmi(height, weight) <= 100:
            raise ValidationError(
                "These two numbers do not fit together. Check the height and weight."
            )
        return cleaned


class CalorieForm(forms.Form):
    age = forms.IntegerField(min_value=15, max_value=90)
    gender = forms.ChoiceField(
        choices=[*GENDERS, ("O", "Other")],
        help_text="The formula differs by sex. Other takes the middle of the two.",
    )
    height_cm = height_field()
    weight_kg = weight_field()
    activity = forms.ChoiceField(choices=ACTIVITIES, initial="LIGHT")
    goal = forms.ChoiceField(choices=GOALS, initial="BALANCED")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("goal") != "LOSE_FAT":
            return cleaned
        height, weight = cleaned.get("height_cm"), cleaned.get("weight_kg")
        if cleaned.get("age") and cleaned["age"] < 18:
            self.add_error(
                "goal",
                "Under 18, ask a doctor or dietitian before you eat less to lose "
                "weight. You can still pick another goal here.",
            )
        elif height and weight and calc_bmi(height, weight) < 18.5:
            self.add_error(
                "goal",
                "Your weight is already low for your height, so we do not give a "
                "weight loss target. Pick another goal, or ask a doctor.",
            )
        return cleaned


class OneRepMaxForm(forms.Form):
    weight_kg = number("Weight lifted (kg)", 1, 600, step="0.5")
    reps = forms.IntegerField(
        label="Reps you managed",
        help_text="1 to 12, stopping when you could do no more",
    )

    def clean_reps(self):
        reps = self.cleaned_data["reps"]
        if not 1 <= reps <= 12:
            raise ValidationError(
                "Use a set of 1 to 12 reps. The estimate is poor above that."
            )
        return reps


class BodyFatForm(forms.Form):
    gender = forms.ChoiceField(
        choices=GENDERS, help_text="The formula exists for these two only"
    )
    height_cm = height_field()
    neck_cm = number("Neck (cm)", 20, 80, help_text="Just below the larynx")
    waist_cm = number(
        "Waist (cm)",
        40,
        250,
        help_text="Men: at the navel. Women: at the narrowest point.",
    )
    hips_cm = number(
        "Hips (cm)", 50, 250, required=False, help_text="Women only, at the widest"
    )

    def clean(self):
        cleaned = super().clean()
        neck, waist = cleaned.get("neck_cm"), cleaned.get("waist_cm")
        if cleaned.get("gender") == "F" and not cleaned.get("hips_cm"):
            if "hips_cm" not in self.errors:
                self.add_error("hips_cm", "Women need the hip measurement as well.")
        if neck and waist and waist <= neck:
            self.add_error("waist_cm", "The waist must be larger than the neck.")
        if not self.errors:
            percent = calc_body_fat_navy(
                cleaned["gender"],
                cleaned["height_cm"],
                neck,
                waist,
                cleaned["hips_cm"] or 0,
            )
            if not 2 <= percent <= 60:
                raise ValidationError(
                    f"These measurements give {percent}% body fat, which cannot be "
                    "right. Measure again, with the tape level and not pulled tight."
                )
        return cleaned


class MacroForm(forms.Form):
    calories = forms.IntegerField(label="Calories a day")
    goal = forms.ChoiceField(choices=GOALS, initial="BALANCED")
    diet_type = forms.ChoiceField(
        label="Diet", choices=DIETS, help_text="Changes the food ideas, not the grams"
    )

    def clean(self):
        cleaned = super().clean()
        calories = cleaned.get("calories")
        if calories is not None and not 1200 <= calories <= 6000:
            self.add_error(
                "calories",
                "Enter 1200 to 6000 calories. Eat less than 1200 only with a doctor's "
                "advice.",
            )
        return cleaned


class HeartRateZoneForm(forms.Form):
    age = forms.IntegerField()
    resting_hr = forms.IntegerField(
        label="Resting heart rate (beats a minute)",
        min_value=30,
        max_value=120,
        help_text="Count your pulse for a minute after sitting still, best on waking",
    )

    def clean_age(self):
        age = self.cleaned_data["age"]
        if not 12 <= age <= 90:
            raise ValidationError("Enter an age from 12 to 90.")
        return age


class WaterIntakeForm(forms.Form):
    weight_kg = forms.DecimalField(
        label="Weight (kg)",
        max_digits=6,
        decimal_places=1,
        widget=forms.NumberInput(attrs={"step": "0.1", "inputmode": "decimal"}),
    )
    activity_minutes = forms.IntegerField(
        label="Exercise today (minutes)", min_value=0, max_value=480, initial=0
    )

    def clean_weight_kg(self):
        weight = self.cleaned_data["weight_kg"]
        if not 25 <= weight <= 350:
            raise ValidationError("Enter a weight from 25 to 350 kg.")
        return weight
