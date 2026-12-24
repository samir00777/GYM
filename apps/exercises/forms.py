"""Exercise library: forms."""

from django import forms
from django.db.models import Q

from apps.core.forms import ListField

from .models import Equipment, Exercise, Muscle
from .services import muscle_choices, trained_by


class ExerciseFilterForm(forms.Form):
    search = forms.CharField(
        required=False,
        max_length=60,
        widget=forms.SearchInput(attrs={"placeholder": "Squat, curl, plank"}),
    )
    muscle = forms.ChoiceField(choices=muscle_choices, required=False)
    equipment = forms.ModelChoiceField(
        Equipment.objects.all(),
        required=False,
        to_field_name="slug",
        empty_label="Any equipment",
    )
    difficulty = forms.ChoiceField(
        choices=[("", "Any level"), *Exercise.Difficulty.choices], required=False
    )

    use_required_attribute = False

    def filter_queryset(self, queryset):
        """Apply the filters that were filled in correctly; ignore the rest."""
        self.is_valid()
        data = self.cleaned_data
        if text := data.get("search"):
            muscles = Muscle.objects.filter(
                Q(name__icontains=text) | Q(latin__icontains=text)
            )
            queryset = queryset.filter(
                Q(name__icontains=text)
                | Q(primary_muscle__name__icontains=text)
                | Q(pk__in=Exercise.objects.filter(targets__in=muscles).values("pk"))
            )
        if muscle := data.get("muscle"):
            most, helps = trained_by(muscle)
            queryset = queryset.filter(
                pk__in=Exercise.objects.filter(most | helps).values("pk")
            )
        if equipment := data.get("equipment"):
            queryset = queryset.filter(equipment=equipment)
        if difficulty := data.get("difficulty"):
            queryset = queryset.filter(difficulty=difficulty)
        return queryset


class CustomExerciseForm(forms.ModelForm):
    class Meta:
        model = Exercise
        fields = [
            "name",
            "primary_muscle",
            "synergists",
            "stabilizers",
            "equipment",
            "mechanics",
            "force",
            "difficulty",
            "instructions",
            "tips",
            "common_mistakes",
            "video_url",
        ]
        field_classes = {
            "synergists": ListField,
            "stabilizers": ListField,
            "equipment": ListField,
        }
        labels = {
            "primary_muscle": "Main muscle",
            "synergists": "Muscles that help",
            "stabilizers": "Muscles that keep you steady",
            "mechanics": "Type",
            "video_url": "Video link",
        }
        help_texts = {
            "instructions": "One step per line.",
            "tips": "One tip per line.",
            "common_mistakes": "One mistake per line.",
            "video_url": "A YouTube or Vimeo link plays on the exercise page.",
        }
        widgets = {
            "synergists": forms.CheckboxSelectMultiple,
            "stabilizers": forms.CheckboxSelectMultiple,
            "equipment": forms.CheckboxSelectMultiple,
            "tips": forms.Textarea(attrs={"rows": 3}),
            "common_mistakes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_name(self):
        """One name per person, and no copy of a library exercise."""
        name = " ".join(self.cleaned_data["name"].split())
        taken = Exercise.objects.filter(
            Q(is_custom=False) | Q(created_by=self.user), name__iexact=name
        )
        if taken.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                "There is already an exercise with this name. Use another name."
            )
        return name
