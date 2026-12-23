"""Trainer directory and profiles: forms."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.forms import ListField
from apps.core.models import Branch
from apps.core.utils import validate_document

from .models import (
    Certification,
    Specialization,
    TrainerAvailability,
    TrainerProfile,
    TrainerReview,
)
from .services import spoken_languages


class TrainerProfileForm(forms.ModelForm):
    class Meta:
        model = TrainerProfile
        fields = [
            "bio",
            "specializations",
            "years_experience",
            "hourly_rate",
            "languages",
            "gender",
            "intro_video_url",
            "is_accepting_clients",
        ]
        field_classes = {"specializations": ListField}
        labels = {
            "specializations": "Specialisations",
            "years_experience": "Years of experience",
            "hourly_rate": "Hourly rate (₹)",
            "intro_video_url": "Intro video",
            "is_accepting_clients": "I am taking new clients",
        }
        help_texts = {
            "bio": "Who you help and how you coach.",
            "gender": "Some members filter by this.",
            "intro_video_url": "A YouTube or Vimeo link.",
        }
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 5}),
            "specializations": forms.CheckboxSelectMultiple,
        }

    def clean_hourly_rate(self):
        rate = self.cleaned_data["hourly_rate"]
        if rate is not None and not 0 <= rate <= 20000:
            raise ValidationError("Enter a rate between ₹0 and ₹20,000.")
        return rate

    def clean_languages(self):
        """Tidy the list: single spaces, no empty or double entries."""
        names = [
            " ".join(name.split()) for name in self.cleaned_data["languages"].split(",")
        ]
        names = list(dict.fromkeys(name for name in names if name))
        if not names:
            raise ValidationError("Enter at least one language.")
        return ", ".join(names)


class CertificationForm(forms.ModelForm):
    class Meta:
        model = Certification
        fields = ["title", "issuer", "year", "document"]
        help_texts = {"document": "PDF, JPG or PNG. Only you and staff can open it."}

    def clean_year(self):
        year = self.cleaned_data["year"]
        if not 1970 <= year <= timezone.localdate().year:
            raise ValidationError("Enter the year you received it.")
        return year

    def clean_document(self):
        document = self.cleaned_data["document"]
        if document and "document" in self.changed_data:
            validate_document(document)
        return document


CertificationFormSet = forms.inlineformset_factory(
    TrainerProfile, Certification, form=CertificationForm, extra=1, max_num=20
)


class AvailabilityForm(forms.ModelForm):
    class Meta:
        model = TrainerAvailability
        fields = ["weekday", "start_time", "end_time", "branch"]
        labels = {"weekday": "Day", "start_time": "From", "end_time": "Until"}
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, trainer, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.trainer = trainer
        self.fields["branch"].empty_label = "Choose a branch"

    def clean(self):
        data = super().clean()
        start, end = data.get("start_time"), data.get("end_time")
        if start is None or end is None or data.get("weekday") is None:
            return data
        if start >= end:
            self.add_error("end_time", "The end must be later than the start.")
            return data
        slot = self.instance
        slot.weekday, slot.start_time, slot.end_time = data["weekday"], start, end
        if slot.overlaps():
            raise ValidationError(
                "You already have hours that cross this time. Remove those first."
            )
        return data


class TrainerReviewForm(forms.ModelForm):
    rating = forms.TypedChoiceField(
        coerce=int,
        choices=[
            (5, "5, excellent"),
            (4, "4, good"),
            (3, "3, fine"),
            (2, "2, poor"),
            (1, "1, bad"),
        ],
        widget=forms.RadioSelect,
    )

    class Meta:
        model = TrainerReview
        fields = ["rating", "comment"]
        labels = {"comment": "What should other members know?"}
        help_texts = {"comment": "Your name is shown with the review."}
        widgets = {"comment": forms.Textarea(attrs={"rows": 4})}

    def clean_rating(self):
        rating = self.cleaned_data["rating"]
        if not 1 <= rating <= 5:
            raise ValidationError("Give between 1 and 5 stars.")
        return rating


class TrainerFilterForm(forms.Form):
    specialization = forms.ModelChoiceField(
        Specialization.objects.all(),
        to_field_name="slug",
        required=False,
        label="Specialisation",
        empty_label="Any",
    )
    branch = forms.ModelChoiceField(
        Branch.objects.all(), to_field_name="slug", required=False, empty_label="Any"
    )
    language = forms.ChoiceField(required=False)
    gender = forms.ChoiceField(
        required=False,
        choices=[("", "Any"), ("F", "Female"), ("M", "Male"), ("O", "Other")],
    )
    max_price = forms.IntegerField(
        required=False,
        min_value=0,
        label="Up to ₹ an hour",
        widget=forms.NumberInput(attrs={"step": 100, "placeholder": "Any"}),
    )
    rating = forms.ChoiceField(
        required=False,
        choices=[("", "Any"), ("4", "4 and up"), ("4.5", "4.5 and up")],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["language"].choices = [
            ("", "Any"),
            *((name, name) for name in spoken_languages()),
        ]
        for field in self.fields.values():
            field.required = False

    def filter_queryset(self, queryset):
        """Trainers that match every filter that was filled in correctly."""
        self.is_valid()
        data = self.cleaned_data
        lookups = {
            "specialization": "specializations",
            "branch": "branch",
            "language": "languages__icontains",
            "gender": "gender",
            "max_price": "hourly_rate__lte",
            "rating": "rating_avg__gte",
        }
        for name, lookup in lookups.items():
            if data.get(name) not in (None, ""):
                queryset = queryset.filter(**{lookup: data[name]})
        return queryset
