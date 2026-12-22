"""Food diary, targets, meal photos and the assistant: forms."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.utils import validate_image

from .models import FoodLog, Meal, NutritionTarget


class FoodLogForm(forms.ModelForm):
    class Meta:
        model = FoodLog
        fields = ["food", "quantity", "meal", "date"]
        labels = {"quantity": "Servings"}
        help_texts = {"quantity": "0.5 is half a serving"}
        widgets = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "quantity": forms.NumberInput(attrs={"step": "0.25", "min": "0.25"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["food"].empty_label = "Choose a food"

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if not 0 < quantity <= 20:
            raise ValidationError("Enter more than 0 and at most 20 servings.")
        return quantity

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date > timezone.localdate():
            raise ValidationError("You can log food for today or an earlier day.")
        return date


class NutritionTargetForm(forms.ModelForm):
    class Meta:
        model = NutritionTarget
        fields = ["calories", "protein_g", "carbs_g", "fat_g", "water_ml"]
        labels = {
            "calories": "Calories (kcal)",
            "protein_g": "Protein (g)",
            "carbs_g": "Carbs (g)",
            "fat_g": "Fat (g)",
            "water_ml": "Water (ml)",
        }

    def clean(self):
        cleaned = super().clean()
        calories, water = cleaned.get("calories"), cleaned.get("water_ml")
        if calories is not None and not 1200 <= calories <= 6000:
            self.add_error(
                "calories",
                "Enter 1200 to 6000 kcal. Eat less than 1200 only with a doctor's "
                "advice.",
            )
        if water is not None and not 500 <= water <= 8000:
            self.add_error("water_ml", "Enter 500 to 8000 ml.")
        grams = [cleaned.get(name) for name in ("protein_g", "carbs_g", "fat_g")]
        if self.errors or None in grams:
            return cleaned
        protein, carbs, fat = grams
        energy = 4 * protein + 4 * carbs + 9 * fat
        if abs(energy - calories) > calories * 0.1:
            raise ValidationError(
                f"The macros add up to {energy} kcal, but the target is {calories} "
                "kcal. Protein and carbs have 4 kcal per gram, fat has 9. Change one "
                "of the numbers."
            )
        return cleaned


class MealPhotoForm(forms.Form):
    photo = forms.ImageField(
        label="Photo of your meal",
        help_text="JPG, PNG or WebP. We do not keep the photo.",
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )
    meal = forms.ChoiceField(choices=Meal.choices)

    def clean_photo(self):
        return validate_image(self.cleaned_data["photo"])


class AssistantQuestionForm(forms.Form):
    question = forms.CharField(
        label="Your question",
        max_length=300,
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "enterkeyhint": "send"},
        ),
    )

    def clean_question(self):
        question = " ".join(self.cleaned_data["question"].split())
        if len(question) < 3:
            raise ValidationError("Write your question in a few words.")
        return question
