"""Fitness tests, posture and rehab: forms."""

import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    FitnessAssessment,
    InjuryRecord,
    PainCheckIn,
    PostureAssessment,
    RehabExercise,
    RehabPlan,
)
from .services import POSTURE_CHECKS, active_clients

ANGLE_LIMIT = 60


def date_input():
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


def check_pain(value):
    if value is None or not 0 <= value <= 10:
        raise ValidationError("Pick a number from 0 (no pain) to 10 (worst pain).")
    return value


def check_not_future(value):
    if value > timezone.localdate():
        raise ValidationError("The date cannot be in the future.")
    return value


class FitnessAssessmentForm(forms.ModelForm):
    class Meta:
        model = FitnessAssessment
        fields = [
            "member",
            "date",
            "resting_hr",
            "blood_pressure",
            "pushups",
            "plank_seconds",
            "sit_reach_cm",
            "notes",
        ]
        widgets = {"date": date_input(), "notes": forms.Textarea(attrs={"rows": 3})}
        labels = {
            "resting_hr": "Resting heart rate (beats a minute)",
            "pushups": "Push-ups without stopping",
            "plank_seconds": "Plank (seconds)",
        }
        help_texts = {
            "resting_hr": "After sitting still for 5 minutes",
            "sit_reach_cm": "Past the toes is positive, short of the toes is negative",
        }

    def __init__(self, *args, trainer, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].queryset = active_clients(trainer)
        self.fields["member"].label = "Client"
        self.fields["member"].empty_label = "Choose a client"

    def clean(self):
        cleaned = super().clean()
        pressure = cleaned.get("blood_pressure")
        if pressure:
            found = re.fullmatch(r"(\d{2,3})\s*/\s*(\d{2,3})", pressure)
            upper, lower = map(int, found.groups()) if found else (0, 0)
            if not (70 <= upper <= 250 and 40 <= lower <= 150 and upper > lower):
                self.add_error(
                    "blood_pressure",
                    "Write the upper number, a slash and the lower number: 120/80.",
                )
            else:
                cleaned["blood_pressure"] = f"{upper}/{lower}"
        if cleaned.get("date") and cleaned["date"] > timezone.localdate():
            self.add_error("date", "The date cannot be in the future.")
        return cleaned


class PostureResultForm(forms.ModelForm):
    """The four angles: filled in by the camera check, or typed by hand.

    No picture is accepted here, because none may leave the person's device.
    """

    source = forms.ChoiceField(
        choices=[("CAMERA", "Camera"), ("MANUAL", "By hand")],
        required=False,
        widget=forms.HiddenInput,
    )

    class Meta:
        model = PostureAssessment
        fields = ["member", *POSTURE_CHECKS]
        labels = {
            "head_forward_deg": "Head forward (degrees)",
            "shoulder_tilt_deg": "Shoulder tilt (degrees)",
            "pelvic_tilt_deg": "Pelvic tilt (degrees)",
            "knee_valgus_deg": "Knee angle (degrees)",
        }
        help_texts = {
            "head_forward_deg": "Side view: ear in front of the shoulder, from upright",
            "shoulder_tilt_deg": "Front view: line between the shoulders, from level",
            "pelvic_tilt_deg": "Side view: trunk against thigh, from a straight line",
            "knee_valgus_deg": "Front view: inwards is positive, outwards negative",
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        for name in POSTURE_CHECKS:
            self.fields[name].widget.attrs.update(
                {"step": "0.1", "min": -ANGLE_LIMIT, "max": ANGLE_LIMIT}
            )
        self.trainer = user.trainer_profile if user.is_trainer() else None
        if self.trainer:
            self.fields["member"].queryset = active_clients(self.trainer)
            self.fields["member"].label = "Client"
            self.fields["member"].empty_label = "Choose a client"
        else:
            del self.fields["member"]
            self.instance.member = user.member_profile

    def clean(self):
        cleaned = super().clean()
        for name in POSTURE_CHECKS:
            value = cleaned.get(name)
            if value is not None and abs(value) > ANGLE_LIMIT:
                self.add_error(
                    name,
                    f"Enter an angle between -{ANGLE_LIMIT} and {ANGLE_LIMIT} degrees.",
                )
        if self.trainer:
            method = PostureAssessment.Method.TRAINER
        elif cleaned.get("source") == "CAMERA":
            method = PostureAssessment.Method.CAMERA
        else:
            method = PostureAssessment.Method.MANUAL
        self.instance.method = method
        self.instance.assessor = self.trainer
        return cleaned


class InjuryForm(forms.ModelForm):
    """muscle_group uses slugs, the same values the body map shapes carry."""

    class Meta:
        model = InjuryRecord
        fields = ["muscle_group", "pain_level", "started_on", "description"]
        labels = {
            "muscle_group": "Where does it hurt",
            "pain_level": "Pain now, from 0 to 10",
            "started_on": "When did it start",
            "description": "What happened",
        }
        help_texts = {
            "muscle_group": "For a joint, pick the muscle next to it",
            "pain_level": "0 is no pain, 10 is the worst pain you can imagine",
        }
        widgets = {
            "started_on": date_input(),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, member, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member
        field = self.fields["muscle_group"]
        field.to_field_name = "slug"
        field.empty_label = "Choose a muscle"

    def clean_pain_level(self):
        return check_pain(self.cleaned_data["pain_level"])

    def clean_started_on(self):
        return check_not_future(self.cleaned_data["started_on"])

    def clean_muscle_group(self):
        muscle = self.cleaned_data["muscle_group"]
        if self.member.injuries.filter(is_active=True, muscle_group=muscle).exists():
            raise ValidationError(
                "You already have an open injury here. Log your pain on that one."
            )
        return muscle


class PainCheckInForm(forms.ModelForm):
    class Meta:
        model = PainCheckIn
        fields = ["pain_level", "notes"]
        labels = {"pain_level": "Pain today, from 0 to 10"}
        help_texts = {
            "pain_level": "0 is no pain, 10 is the worst pain you can imagine",
            "notes": "What made it better or worse",
        }

    def clean_pain_level(self):
        return check_pain(self.cleaned_data["pain_level"])


class RehabPlanForm(forms.ModelForm):
    class Meta:
        model = RehabPlan
        fields = ["injury", "start_date", "weeks", "notes"]
        widgets = {
            "start_date": date_input(),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {"injury": "Client and injury", "weeks": "Length in weeks"}
        help_texts = {"notes": "What to watch for, and when to stop"}

    def __init__(self, *args, trainer, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["injury"]
        field.queryset = (
            InjuryRecord.objects.filter(
                is_active=True, member__in=active_clients(trainer).values("pk")
            )
            .select_related("member__user", "muscle_group")
            .order_by("member__user__first_name", "-started_on")
        )
        field.empty_label = "Choose an open injury"
        field.label_from_instance = lambda injury: f"{injury.member.user}: {injury}"

    def clean_weeks(self):
        weeks = self.cleaned_data["weeks"]
        if not 1 <= weeks <= 26:
            raise ValidationError("A plan can run for 1 to 26 weeks.")
        return weeks


class RehabExerciseForm(forms.ModelForm):
    class Meta:
        model = RehabExercise
        fields = ["exercise", "sets", "reps", "times_per_week"]
        labels = {"times_per_week": "Times a week"}

    def clean_sets(self):
        sets = self.cleaned_data["sets"]
        if not 1 <= sets <= 10:
            raise ValidationError("Enter 1 to 10 sets.")
        return sets


class BaseRehabExerciseFormSet(forms.BaseInlineFormSet):
    def __init__(self, *args, trainer, **kwargs):
        from django.db.models import Q

        from apps.exercises.models import Exercise

        super().__init__(*args, **kwargs)
        exercises = Exercise.objects.filter(
            Q(is_custom=False) | Q(created_by=trainer.user)
        )
        # One query for the choices of every row.
        choices = [("", "Choose an exercise"), *((e.pk, e.name) for e in exercises)]
        for form in self.forms:
            form.fields["exercise"].queryset = exercises
            form.fields["exercise"].choices = choices

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        chosen = [
            form.cleaned_data["exercise"]
            for form in self.forms
            if form.cleaned_data.get("exercise")
        ]
        if not chosen:
            raise ValidationError("Add at least one exercise.")
        if len(chosen) != len(set(chosen)):
            raise ValidationError("An exercise is in the plan twice. Keep one.")


RehabExerciseFormSet = forms.inlineformset_factory(
    RehabPlan,
    RehabExercise,
    form=RehabExerciseForm,
    formset=BaseRehabExerciseFormSet,
    extra=5,
    max_num=12,
    can_delete=False,
)
