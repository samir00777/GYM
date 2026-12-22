from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from apps.core.models import Branch
from apps.trainers.models import TrainerProfile

from . import services
from .models import ClassType, FacilitySlot


class ClassFilterForm(forms.Form):
    """Filters the timetable. Unknown values are ignored."""

    TIMES = [
        ("", "Any time"),
        ("morning", "Morning, before 12"),
        ("afternoon", "Afternoon, 12 to 5"),
        ("evening", "Evening, after 5"),
    ]

    branch = forms.ModelChoiceField(
        queryset=Branch.objects.all(), required=False, empty_label=None
    )
    class_type = forms.ModelChoiceField(
        queryset=ClassType.objects.all(), required=False, empty_label="All classes"
    )
    trainer = forms.ModelChoiceField(
        queryset=TrainerProfile.objects.select_related("user"),
        required=False,
        empty_label="All trainers",
    )
    time = forms.ChoiceField(choices=TIMES, required=False, label="Time of day")
    women_only = forms.BooleanField(required=False, label="Women-only classes")

    def filter_queryset(self, queryset):
        self.is_valid()
        data = self.cleaned_data
        if data.get("branch"):
            queryset = queryset.filter(studio__branch=data["branch"])
        if data.get("class_type"):
            queryset = queryset.filter(class_type=data["class_type"])
        if data.get("trainer"):
            queryset = queryset.filter(trainer=data["trainer"])
        hours = {
            "morning": Q(starts_at__hour__lt=12),
            "afternoon": Q(starts_at__hour__gte=12, starts_at__hour__lt=17),
            "evening": Q(starts_at__hour__gte=17),
        }.get(data.get("time"))
        if hours:
            queryset = queryset.filter(hours)
        if data.get("women_only"):
            queryset = queryset.filter(women_only=True)
        return queryset


class BookingForm(forms.Form):
    spot_label = forms.CharField(max_length=6, required=False)

    def __init__(self, *args, session, **kwargs):
        super().__init__(*args, **kwargs)
        self.session = session

    def clean_spot_label(self):
        spot = self.cleaned_data["spot_label"].strip()
        if spot and not self.session.is_full():
            if spot not in services.spot_labels(self.session):
                raise ValidationError("This spot is not on the map.")
            if spot in services.taken_spots(self.session):
                raise ValidationError(f"Spot {spot} is taken. Choose another one.")
        return spot


class FacilityBookingForm(forms.Form):
    slot = forms.ModelChoiceField(
        queryset=FacilitySlot.objects.select_related("branch"),
        error_messages={
            "required": "Choose a slot.",
            "invalid_choice": "This slot does not exist any more.",
        },
    )

    def __init__(self, *args, member, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member

    def clean(self):
        data = super().clean()
        if data.get("slot"):
            services.check_facility_booking(data["slot"], self.member)
        return data


class VideoFilterForm(forms.Form):
    LENGTHS = [("", "Any length"), ("15", "Up to 15 min"), ("30", "Up to 30 min")]

    class_type = forms.ModelChoiceField(
        queryset=ClassType.objects.filter(videos__isnull=False).distinct(),
        required=False,
        empty_label="All types",
        label="Type",
    )
    level = forms.ChoiceField(required=False)
    length = forms.ChoiceField(choices=LENGTHS, required=False)
    no_equipment = forms.BooleanField(required=False, label="No equipment")

    def __init__(self, *args, **kwargs):
        from .models import OnDemandVideo

        super().__init__(*args, **kwargs)
        self.fields["level"].choices = [
            ("", "Any level"),
            *OnDemandVideo.Level.choices,
        ]
