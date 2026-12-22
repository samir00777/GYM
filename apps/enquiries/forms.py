"""Membership enquiries and trial passes: forms."""

from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.core.models import Branch
from apps.core.utils import clean_indian_phone

from .models import Enquiry, FollowUp

TRIAL_DAYS_AHEAD = 30


class HoneypotMixin(forms.Form):
    """A field people never see. Bots fill it in, and the form is refused."""

    website = forms.CharField(
        required=False,
        label="Leave this empty",
        widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}),
    )

    def clean(self):
        data = super().clean()
        if self.cleaned_data.get("website"):
            raise ValidationError(
                "We could not accept this form. Reload the page and try again, "
                "or call the branch."
            )
        return data


class EnquiryForm(HoneypotMixin, forms.ModelForm):
    class Meta:
        model = Enquiry
        fields = [
            "name",
            "phone",
            "email",
            "branch",
            "interest",
            "preferred_time",
            "source",
            "message",
        ]
        labels = {
            "interest": "I am interested in",
            "preferred_time": "Best time to call",
            "source": "How did you hear about us?",
        }
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(
                attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel"}
            ),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "message": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, is_staff=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].empty_label = "Choose a branch"
        if not is_staff:
            self.fields["source"].choices = [
                choice
                for choice in Enquiry.Source.choices
                if choice[0] != Enquiry.Source.WALK_IN
            ]

    def clean_phone(self):
        return clean_indian_phone(self.cleaned_data["phone"])

    def clean(self):
        data = super().clean()
        message = data.get("message", "")
        if message.lower().count("http") > 2:
            self.add_error("message", "Please leave out the links.")
        return data


class FollowUpForm(forms.ModelForm):
    class Meta:
        model = FollowUp
        fields = ["channel", "notes", "next_follow_up_at"]
        labels = {
            "channel": "How you reached them",
            "notes": "What was said",
            "next_follow_up_at": "Next follow-up",
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
            "next_follow_up_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
        }

    def clean_next_follow_up_at(self):
        moment = self.cleaned_data["next_follow_up_at"]
        if moment and moment <= timezone.now():
            raise ValidationError("Pick a time in the future.")
        return moment


class TrialPassForm(HoneypotMixin):
    name = forms.CharField(
        max_length=80, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    phone = forms.CharField(
        max_length=20,
        widget=forms.TextInput(
            attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel"}
        ),
    )
    email = forms.EmailField(
        help_text="We send your pass here.",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    branch = forms.ModelChoiceField(Branch.objects.all(), empty_label="Choose a branch")
    valid_on = forms.DateField(
        label="Day of your visit",
        help_text="The pass works for one full day.",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["valid_on"].widget.attrs.update(
            min=today.isoformat(),
            max=(today + timedelta(days=TRIAL_DAYS_AHEAD)).isoformat(),
        )

    def clean_phone(self):
        return clean_indian_phone(self.cleaned_data["phone"])

    def clean_valid_on(self):
        day, today = self.cleaned_data["valid_on"], timezone.localdate()
        if day < today:
            raise ValidationError("Pick today or a later day.")
        if day > today + timedelta(days=TRIAL_DAYS_AHEAD):
            raise ValidationError(
                f"Pick a day within the next {TRIAL_DAYS_AHEAD} days."
            )
        return day


class AssignForm(forms.Form):
    """A manager hands a lead to someone of the branch."""

    assigned_to = forms.ModelChoiceField(
        None, required=False, label="Assigned to", empty_label="Nobody"
    )

    def __init__(self, *args, staff, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = staff


class LeadFilterForm(forms.Form):
    q = forms.CharField(
        required=False,
        label="Search",
        widget=forms.TextInput(
            attrs={"type": "search", "placeholder": "Name, phone or email"}
        ),
    )
    status = forms.ChoiceField(
        required=False, choices=[("", "Board"), *Enquiry.Status.choices]
    )
    interest = forms.ChoiceField(
        required=False, choices=[("", "Any"), *Enquiry.Interest.choices]
    )
    source = forms.ChoiceField(
        required=False, choices=[("", "Any"), *Enquiry.Source.choices]
    )
    branch = forms.ModelChoiceField(
        Branch.objects.all(), required=False, empty_label="All branches"
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if user.role != "ADMIN":
            del self.fields["branch"]

    def filter_queryset(self, queryset):
        """Leads that match every filter that was filled in correctly."""
        self.is_valid()
        data = self.cleaned_data
        if data.get("q"):
            word = data["q"].strip()
            queryset = queryset.filter(
                Q(name__icontains=word)
                | Q(phone__icontains=word)
                | Q(email__icontains=word)
            )
        for name in ("status", "interest", "source", "branch"):
            if data.get(name):
                queryset = queryset.filter(**{name: data[name]})
        return queryset
