"""Fitness programs and workout of the day: forms."""

import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django import forms
from django.utils import timezone

from apps.core.forms import ListField
from apps.core.utils import validate_image
from apps.exercises.models import Exercise, MuscleGroup

from .models import (
    DailyWorkout,
    Program,
    ProgramDay,
    ProgramExercise,
    ProgramWeek,
    WODScore,
)

MAX_WEEKS = 16


class ProgramFilterForm(forms.Form):
    DURATIONS = {"short": (1, 4), "medium": (5, 8), "long": (9, 52)}

    goal = forms.ChoiceField(
        choices=[("", "Any goal"), *Program.Goal.choices], required=False
    )
    level = forms.ChoiceField(
        choices=[("", "Any level"), *Program.Level.choices], required=False
    )
    days = forms.TypedChoiceField(
        label="Days per week",
        choices=[("", "Any"), *((n, n) for n in range(1, 8))],
        coerce=int,
        empty_value=None,
        required=False,
    )
    duration = forms.ChoiceField(
        label="Length",
        choices=[
            ("", "Any length"),
            ("short", "Up to 4 weeks"),
            ("medium", "5 to 8 weeks"),
            ("long", "9 weeks or more"),
        ],
        required=False,
    )
    equipment = forms.ChoiceField(
        choices=[("", "Any equipment"), *Program.EquipmentLevel.choices],
        required=False,
    )
    gender_focus = forms.ChoiceField(
        label="Made for",
        choices=[("", "Anyone"), ("WOMEN", "Women"), ("MEN", "Men")],
        required=False,
    )

    use_required_attribute = False

    def filter_queryset(self, queryset):
        """Apply the filters that were filled in correctly; ignore the rest."""
        self.is_valid()
        data = self.cleaned_data
        for name, lookup in {
            "goal": "goal",
            "level": "level",
            "days": "days_per_week",
            "equipment": "equipment",
        }.items():
            if data.get(name):
                queryset = queryset.filter(**{lookup: data[name]})
        if data.get("duration"):
            queryset = queryset.filter(
                duration_weeks__range=self.DURATIONS[data["duration"]]
            )
        if data.get("gender_focus"):
            # A program for everyone also suits women and men.
            queryset = queryset.filter(gender_focus__in=[data["gender_focus"], "ALL"])
        return queryset


class EnrollForm(forms.Form):
    start_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Day 1 of the program. Today's workout is worked out from this date.",
    )

    def clean_start_date(self):
        day, today = self.cleaned_data["start_date"], timezone.localdate()
        if day < today:
            raise forms.ValidationError("Choose today or a later date.")
        if day > today + timedelta(days=60):
            raise forms.ValidationError("Choose a date in the next 60 days.")
        return day


class WODScoreForm(forms.ModelForm):
    score = forms.CharField(max_length=10)

    class Meta:
        model = WODScore
        fields = ["score", "is_rx", "notes"]
        labels = {"is_rx": "I did the Rx version"}

    def __init__(self, *args, wod, **kwargs):
        super().__init__(*args, **kwargs)
        self.wod = wod
        field = self.fields["score"]
        if wod.score_type == DailyWorkout.ScoreType.TIME:
            field.label, field.help_text = "Your time", "Minutes and seconds, as 12:30."
        elif wod.score_type == DailyWorkout.ScoreType.WEIGHT:
            field.label, field.help_text = "Weight in kg", ""
            field.widget.attrs["inputmode"] = "decimal"
        else:
            field.label = "Total reps or rounds"
            field.widget.attrs["inputmode"] = "numeric"
        if self.instance.pk:
            from .services import format_wod_score

            text = format_wod_score(wod, self.instance.score)
            self.initial["score"] = text.split()[0]

    def clean_score(self):
        """Turn the text into the number that is stored: seconds, reps or kilos."""
        text = self.cleaned_data["score"].strip()
        types = DailyWorkout.ScoreType
        if self.wod.score_type == types.TIME:
            found = re.fullmatch(r"(\d{1,3}):([0-5]\d)", text)
            if not found:
                raise forms.ValidationError("Enter the time as 12:30.")
            score = Decimal(int(found[1]) * 60 + int(found[2]))
            if self.wod.time_cap and score > self.wod.time_cap * 60:
                raise forms.ValidationError(
                    f"The time cap is {self.wod.time_cap} minutes."
                )
        else:
            try:
                score = Decimal(text)
            except InvalidOperation:
                raise forms.ValidationError("Enter a number.") from None
            if not score.is_finite() or score >= 100000:
                raise forms.ValidationError("Enter a smaller number.")
            if self.wod.score_type == types.REPS and score != int(score):
                raise forms.ValidationError("Enter a whole number.")
            score = score.quantize(Decimal("0.01"))
        if score <= 0:
            raise forms.ValidationError("The score must be more than 0.")
        return score


class ProgramGeneratorForm(forms.Form):
    goal = forms.ChoiceField(choices=Program.Goal.choices)
    days = forms.TypedChoiceField(
        label="Days per week", choices=[(n, n) for n in range(2, 7)], coerce=int
    )
    equipment = forms.ChoiceField(
        label="What you can use", choices=Program.EquipmentLevel.choices
    )
    level = forms.ChoiceField(label="Your level", choices=Program.Level.choices)
    minutes = forms.IntegerField(
        label="Minutes per session",
        min_value=20,
        max_value=120,
        initial=60,
        widget=forms.NumberInput(attrs={"step": 5}),
    )
    injuries = ListField(
        MuscleGroup.objects.all(),
        label="Sore or injured muscles",
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Exercises that train these muscles are left out.",
    )

    def clean(self):
        """Refuse plans that leave too little rest or too little time."""
        data = super().clean()
        days, level, minutes = (
            data.get("days"),
            data.get("level"),
            data.get("minutes"),
        )
        if level == "BEGINNER" and days and days > 4:
            self.add_error(
                "days",
                "As a beginner, train up to 4 days a week so your body can recover.",
            )
        if data.get("goal") == "GAIN_STRENGTH" and minutes and minutes < 40:
            self.add_error(
                "minutes",
                "Heavy lifts need long rests. Allow 40 minutes or more for strength.",
            )
        return data


class ProgramForm(forms.ModelForm):
    """Program details in the builder. Weeks, days and exercises are formsets below."""

    class Meta:
        model = Program
        fields = [
            "title",
            "summary",
            "category",
            "goal",
            "level",
            "duration_weeks",
            "days_per_week",
            "minutes_per_session",
            "equipment",
            "gender_focus",
            "cover",
            "is_premium",
            "is_published",
        ]
        labels = {
            "duration_weeks": "Weeks",
            "days_per_week": "Training days a week",
            "minutes_per_session": "Minutes per session",
            "gender_focus": "Made for",
            "is_premium": "Premium: only members with an active membership see all of it",
            "is_published": "Published: everyone can find it. Leave off to keep a draft",
        }
        widgets = {"summary": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].empty_label = "No category"
        self.fields["duration_weeks"].widget.attrs.update(min=1, max=MAX_WEEKS)
        self.fields["days_per_week"].widget.attrs.update(min=1, max=7)
        self.fields["minutes_per_session"].widget.attrs.update(min=10, max=180, step=5)

    def clean_days_per_week(self):
        days = self.cleaned_data["days_per_week"]
        if not 1 <= days <= 7:
            raise forms.ValidationError("Choose 1 to 7 training days.")
        return days

    def clean_duration_weeks(self):
        weeks = self.cleaned_data["duration_weeks"]
        if not 1 <= weeks <= MAX_WEEKS:
            raise forms.ValidationError(f"Choose 1 to {MAX_WEEKS} weeks.")
        return weeks

    def clean_minutes_per_session(self):
        minutes = self.cleaned_data["minutes_per_session"]
        if not 10 <= minutes <= 180:
            raise forms.ValidationError("Choose 10 to 180 minutes.")
        return minutes

    def clean_cover(self):
        cover = self.cleaned_data.get("cover")
        return validate_image(cover) if cover and "cover" in self.files else cover


class ProgramWeekForm(forms.ModelForm):
    repeat = forms.BooleanField(
        label="Same days as the last week you wrote", required=False
    )

    class Meta:
        model = ProgramWeek
        fields = ["focus", "is_deload"]
        labels = {"is_deload": "Deload week"}


class ProgramDayForm(forms.ModelForm):
    class Meta:
        model = ProgramDay
        fields = ["title", "notes"]
        widgets = {"notes": forms.TextInput(attrs={"maxlength": 300})}


class ProgramExerciseForm(forms.ModelForm):
    """One line of a training day. The exercise list is shared by all lines."""

    class Meta:
        model = ProgramExercise
        fields = [
            "exercise",
            "sets",
            "reps",
            "target_rir",
            "rest_seconds",
            "scaled_alternative",
            "tempo",
            "notes",
        ]

    def __init__(self, *args, choices=(), exercises=None, **kwargs):
        super().__init__(*args, **kwargs)
        exercises = exercises or {}

        def to_exercise(value) -> Exercise:
            try:
                return exercises[int(value)]
            except KeyError:
                raise ValueError(value) from None

        for name, label, empty, required in (
            ("exercise", "Exercise", "Choose an exercise", True),
            ("scaled_alternative", "Easier option", "None", False),
        ):
            self.fields[name] = forms.TypedChoiceField(
                label=label,
                choices=[("", empty), *choices],
                coerce=to_exercise,
                empty_value=None,
                required=required,
            )
        # A model instance in initial would not match the option values.
        for name in ("exercise", "scaled_alternative"):
            value = self.initial.get(name)
            self.initial[name] = getattr(value, "pk", value)
        for name, hint in (("reps", "8-12"), ("tempo", "3-1-1"), ("notes", "")):
            self.fields[name].widget.attrs["placeholder"] = hint
            self.fields[name].help_text = ""
        self.fields["target_rir"].label = "RIR"
        self.fields["rest_seconds"].label = "Rest (s)"
        self.fields["sets"].widget.attrs.update(min=1, max=20)
        self.fields["target_rir"].widget.attrs.update(min=0, max=5)
        self.fields["rest_seconds"].widget.attrs.update(min=0, max=900, step=15)

    def clean_sets(self):
        sets = self.cleaned_data["sets"]
        if not 1 <= sets <= 20:
            raise forms.ValidationError("Use 1 to 20 sets.")
        return sets

    def clean_rest_seconds(self):
        rest = self.cleaned_data["rest_seconds"]
        if rest > 900:
            raise forms.ValidationError("Rest up to 900 seconds.")
        return rest


def _formset(form, maximum):
    return forms.formset_factory(
        form, extra=0, max_num=maximum, absolute_max=maximum, validate_max=True
    )


WeekFormSet = _formset(ProgramWeekForm, MAX_WEEKS)
DayFormSet = _formset(ProgramDayForm, 7)
ExerciseFormSet = _formset(ProgramExerciseForm, 20)

# Without this Django skips forms that were left completely blank.
CHECK_BLANK = {"empty_permitted": False}


class ProgramPlanForm:
    """The weeks, days and exercises of the builder, as formsets inside formsets.

    Field names look like weeks-0-days-1-exercises-2-sets. A week marked as a repeat
    has no days of its own.
    """

    def __init__(self, data=None, *, choices, exercises, plan=None):
        self.line_options = {
            "choices": choices,
            "exercises": exercises,
            **CHECK_BLANK,
        }
        self.errors: list[str] = []
        plan = plan or []
        self.weeks = WeekFormSet(
            data,
            prefix="weeks",
            form_kwargs=CHECK_BLANK,
            initial=[
                {
                    "focus": week["focus"],
                    "is_deload": week["is_deload"],
                    "repeat": week["days"] is None,
                }
                for week in plan
            ],
        )
        for index, week in enumerate(self.weeks.forms):
            saved = plan[index]["days"] or [] if index < len(plan) else []
            week.days = self._days(data, f"weeks-{index}-days", saved)

    @staticmethod
    def _with_counts(data, prefix):
        """A repeated week posts no days, so give its empty formsets their counts."""
        if data is None or f"{prefix}-TOTAL_FORMS" in data:
            return data
        return {f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0}

    def _days(self, data, prefix, saved):
        data = self._with_counts(data, prefix)
        days = DayFormSet(
            data,
            prefix=prefix,
            form_kwargs=CHECK_BLANK,
            initial=[{"title": day["title"], "notes": day["notes"]} for day in saved],
        )
        for index, day in enumerate(days.forms):
            lines = saved[index]["exercises"] if index < len(saved) else []
            day.lines = self._lines(data, f"{prefix}-{index}-exercises", lines)
        return days

    def _lines(self, data, prefix, saved):
        data = self._with_counts(data, prefix)
        return ExerciseFormSet(
            data, prefix=prefix, initial=saved, form_kwargs=self.line_options
        )

    def blank_week(self):
        """Template row for the script, with __w__ in place of the week number."""
        week = self.weeks.empty_form
        week.prefix = "weeks-__w__"
        return week

    def blank_day(self):
        day = DayFormSet(prefix="weeks-__w__-days").empty_form
        day.prefix = "weeks-__w__-days-__d__"
        return day

    def blank_line(self):
        line = ExerciseFormSet(
            prefix="weeks-__w__-days-__d__-exercises", form_kwargs=self.line_options
        ).empty_form
        line.prefix = "weeks-__w__-days-__d__-exercises-__e__"
        return line

    def is_valid(self, weeks: int, days: int) -> bool:
        """Check every line, and that the plan has the promised weeks and days."""
        self.errors = []
        valid = self.weeks.is_valid()
        if len(self.weeks.forms) != weeks:
            self.errors.append(
                f"The plan has {len(self.weeks.forms)} weeks, but the program says "
                f"{weeks}."
            )
        for number, week in enumerate(self.weeks.forms, start=1):
            if week.is_valid() and week.cleaned_data.get("repeat"):
                if number == 1:
                    self.errors.append("Week 1 needs its own days.")
                continue
            valid = week.days.is_valid() and valid
            if len(week.days.forms) != days:
                self.errors.append(
                    f"Week {number} has {len(week.days.forms)} training days, but the "
                    f"program says {days}."
                )
            for index, day in enumerate(week.days.forms, start=1):
                valid = day.lines.is_valid() and valid
                if not day.lines.forms:
                    self.errors.append(
                        f"Week {number}, day {index} has no exercises yet."
                    )
        return valid and not self.errors

    def plan(self) -> list[dict]:
        """The checked plan, in the shape services.save_program_plan takes."""
        from .services import LINE_FIELDS

        return [
            {
                "focus": week.cleaned_data.get("focus", ""),
                "is_deload": week.cleaned_data.get("is_deload", False),
                "days": (
                    None
                    if week.cleaned_data.get("repeat")
                    else [
                        {
                            "title": day.cleaned_data["title"],
                            "notes": day.cleaned_data["notes"],
                            "exercises": [
                                {name: line.cleaned_data[name] for name in LINE_FIELDS}
                                for line in day.lines.forms
                            ],
                        }
                        for day in week.days.forms
                    ]
                ),
            }
            for week in self.weeks.forms
        ]
