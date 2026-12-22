"""Body progress and habits: forms."""

from pathlib import PurePath

from django import forms
from django.db.models import DecimalField
from django.utils import timezone

from apps.core.utils import validate_image

from .models import BodyMeasurement, Habit, HabitLog, ProgressPhoto

MAX_CSV_MB = 2


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _not_in_future(day):
    if day > timezone.localdate():
        raise forms.ValidationError("Choose today or an earlier date.")
    return day


class MeasurementForm(forms.ModelForm):
    class Meta:
        model = BodyMeasurement
        fields = [
            "date",
            "weight_kg",
            "body_fat_percent",
            "chest_cm",
            "waist_cm",
            "hips_cm",
            "arm_cm",
            "thigh_cm",
        ]
        labels = {
            "weight_kg": "Weight (kg)",
            "body_fat_percent": "Body fat (%)",
            "chest_cm": "Chest (cm)",
            "waist_cm": "Waist (cm)",
            "hips_cm": "Hips (cm)",
            "arm_cm": "Arm (cm)",
            "thigh_cm": "Thigh (cm)",
        }
        widgets = {"date": _date_input()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.DecimalField):
                field.widget.attrs["inputmode"] = "decimal"

    def clean_date(self):
        return _not_in_future(self.cleaned_data["date"])

    def clean(self):
        """At least one number, or there is nothing to save."""
        data = super().clean()
        numbers = [
            field.name
            for field in BodyMeasurement._meta.fields
            if isinstance(field, DecimalField)
        ]
        if not self.errors and all(data.get(name) is None for name in numbers):
            raise forms.ValidationError("Fill in at least one measurement.")
        return data


class ProgressPhotoForm(forms.ModelForm):
    class Meta:
        model = ProgressPhoto
        fields = ["image", "pose", "date"]
        labels = {"image": "Photo"}
        help_texts = {"image": "JPG, PNG or WebP, up to 5 MB."}
        widgets = {
            "date": _date_input(),
            "image": forms.FileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
        }

    def clean_image(self):
        return validate_image(self.cleaned_data["image"])

    def clean_date(self):
        return _not_in_future(self.cleaned_data["date"])


class HabitForm(forms.ModelForm):
    """A habit of the member's own."""

    class Meta:
        model = Habit
        fields = ["name", "target", "unit"]
        labels = {"target": "Daily target"}

    def __init__(self, *args, member=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if self.member and self.member.habits.filter(name__iexact=name).exists():
            raise forms.ValidationError("You already track a habit with this name.")
        return name


class HabitLogForm(forms.ModelForm):
    class Meta:
        model = HabitLog
        fields = ["value"]

    def clean_value(self):
        value = self.cleaned_data["value"]
        if value > 200000:
            raise forms.ValidationError("Enter a smaller number.")
        return value


class WearableImportForm(forms.Form):
    csv_file = forms.FileField(
        label="CSV file",
        help_text=f"Up to {MAX_CSV_MB} MB.",
        widget=forms.FileInput(attrs={"accept": ".csv,text/csv"}),
    )

    def clean_csv_file(self):
        upload = self.cleaned_data["csv_file"]
        if PurePath(upload.name).suffix.lower() != ".csv":
            raise forms.ValidationError("Choose a file that ends in .csv.")
        if upload.size > MAX_CSV_MB * 1024 * 1024:
            raise forms.ValidationError(f"The file must be {MAX_CSV_MB} MB or smaller.")
        return upload
