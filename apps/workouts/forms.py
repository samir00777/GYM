"""Workout logger: forms."""

from decimal import Decimal

from django import forms

from apps.exercises.services import visible_exercises

from .models import SetLog, WorkoutSession

MAX_WEIGHT_KG = 600


class WorkoutSessionForm(forms.ModelForm):
    class Meta:
        model = WorkoutSession
        fields = ["title", "mood", "notes"]
        labels = {"title": "Name", "mood": "How did it feel?"}
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = False
        self.fields["mood"].choices = [
            ("", "Rather not say"),
            *WorkoutSession.Mood.choices,
        ]
        self.kept_title = self.instance.title

    def clean(self):
        """A cleared name keeps the one the workout had."""
        data = super().clean()
        if "title" in data:
            data["title"] = data["title"].strip() or self.kept_title
        return data


def error_lines(form: forms.BaseForm) -> list[str]:
    """Every error with the name of its field in front, for a list above the form."""
    return [
        f"{form[name].label}: {error}" if name in form.fields else error
        for name, errors in form.errors.items()
        for error in errors
    ]


class SetLogForm(forms.ModelForm):
    """One set. client_id and rest_seconds come from the logger script."""

    weight_kg = forms.DecimalField(
        label="Weight (kg)",
        required=False,
        decimal_places=2,
        max_digits=6,
        widget=forms.NumberInput(
            attrs={"step": "any", "min": 0, "inputmode": "decimal"}
        ),
    )
    rest_seconds = forms.IntegerField(
        label="Rest after it (s)",
        required=False,
        min_value=10,
        max_value=900,
        widget=forms.NumberInput(attrs={"step": 5, "inputmode": "numeric"}),
    )
    client_id = forms.CharField(required=False, max_length=40, widget=forms.HiddenInput)

    class Meta:
        model = SetLog
        fields = ["exercise", "set_type", "weight_kg", "reps", "rir", "rpe"]
        labels = {"set_type": "Set type"}
        widgets = {
            "reps": forms.NumberInput(attrs={"inputmode": "numeric"}),
            "rir": forms.NumberInput(attrs={"min": 0, "max": 10}),
            "rpe": forms.NumberInput(attrs={"min": 1, "max": 10, "step": 0.5}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["exercise"].queryset = visible_exercises(user)
        self.fields["exercise"].error_messages["required"] = "Choose an exercise."

    def clean_rir(self):
        rir = self.cleaned_data["rir"]
        if rir is not None and rir > 10:
            raise forms.ValidationError("RIR goes from 0 to 10.")
        return rir

    def clean_rpe(self):
        rpe = self.cleaned_data["rpe"]
        if rpe is not None and not 1 <= rpe <= 10:
            raise forms.ValidationError("RPE goes from 1 to 10.")
        return rpe

    def clean_weight_kg(self):
        """Blank means bodyweight, which is stored as 0."""
        weight = self.cleaned_data["weight_kg"]
        if weight is None:
            return Decimal(0)
        if not 0 <= weight <= MAX_WEIGHT_KG:
            raise forms.ValidationError(f"Enter a weight from 0 to {MAX_WEIGHT_KG} kg.")
        return weight
