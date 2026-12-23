"""Gym tours: forms."""

from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.core.forms import HoneypotMixin, OffersMixin
from apps.core.models import Branch
from apps.core.utils import check_year, clean_indian_phone

from .models import TourBooking, TourFeedback, TourSlot

MAX_REPEAT_DAYS = 30


class TourFilterForm(forms.Form):
    """Branch and first day of the public tour calendar."""

    branch = forms.ModelChoiceField(
        Branch.objects.all(), to_field_name="slug", required=False, empty_label=None
    )
    date = forms.DateField(
        required=False,
        validators=[check_year],
        label="From",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )


class TourBookingForm(OffersMixin, HoneypotMixin, forms.ModelForm):
    class Meta:
        model = TourBooking
        fields = ["slot", "name", "phone", "email", "notes"]
        labels = {"notes": "Anything we should know?"}
        help_texts = {
            "email": "We send the confirmation and reminders here.",
            "notes": "For example, what you want to see or an injury.",
        }
        widgets = {
            "slot": forms.HiddenInput,
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(
                attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel"}
            ),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    field_order = ["slot", "name", "phone", "email", "notes", "offers"]

    def __init__(self, *args, is_staff=False, **kwargs):
        super().__init__(*args, **kwargs)
        if is_staff:
            del self.fields["offers"]

    def clean_slot(self):
        slot = self.cleaned_data["slot"]
        if not slot.is_bookable():
            raise ValidationError("This tour is full or closed. Pick another time.")
        return slot

    def clean_phone(self):
        return clean_indian_phone(self.cleaned_data["phone"])


class TourSlotForm(forms.ModelForm):
    repeat_days = forms.IntegerField(
        min_value=0,
        max_value=MAX_REPEAT_DAYS,
        initial=0,
        required=False,
        label="Repeat on the next days",
        help_text="0 adds one slot. 6 adds the same time on the 6 days after it too.",
    )

    class Meta:
        model = TourSlot
        fields = ["branch", "starts_at", "capacity", "guide"]
        labels = {"starts_at": "Starts", "capacity": "Places", "guide": "Guide"}
        widgets = {
            "starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            )
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        guides = get_user_model().objects.filter(
            is_active=True, role__in=["FRONT_DESK", "BRANCH_MANAGER", "TRAINER"]
        )
        if user.role != "ADMIN":
            self.fields["branch"].queryset = Branch.objects.filter(
                pk=user.home_branch_id
            )
            self.fields["branch"].empty_label = None
            guides = guides.filter(
                Q(home_branch=user.home_branch_id)
                | Q(trainer_profile__branch=user.home_branch_id)
            )
        self.fields["guide"].queryset = guides
        self.fields["guide"].empty_label = "Decide later"

    def clean(self):
        from apps.administration.services import user_branch_id

        data = super().clean()
        branch, starts_at = data.get("branch"), data.get("starts_at")
        guide = data.get("guide")
        if starts_at and starts_at <= timezone.now():
            self.add_error("starts_at", "Pick a time in the future.")
        elif branch and starts_at:
            if TourSlot.objects.filter(branch=branch, starts_at=starts_at).exists():
                self.add_error("starts_at", "This branch already has a tour then.")
            elif not self._is_open(branch, starts_at):
                self.add_error("starts_at", f"{branch} is closed at that time.")
        if branch and guide and user_branch_id(guide) not in (None, branch.pk):
            self.add_error("guide", f"{guide} works at another branch.")
        data["repeat_days"] = data.get("repeat_days") or 0
        return data

    @staticmethod
    def _is_open(branch, starts_at) -> bool:
        """Checks opening hours; a branch without hours for that day counts as closed."""
        if branch.is_24x7 or not branch.opening_hours:
            return True
        local = timezone.localtime(starts_at)
        hours = branch.opening_hours.get(str(local.weekday()))
        return bool(hours) and hours[0] <= local.strftime("%H:%M") < hours[1]

    def slot_times(self) -> list:
        """The chosen moment and the same local time on the days after it."""
        first = timezone.localtime(self.cleaned_data["starts_at"])
        return [
            first + timedelta(days=offset)
            for offset in range(self.cleaned_data["repeat_days"] + 1)
        ]


class TourFeedbackForm(forms.ModelForm):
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
        label="How was the tour?",
    )

    class Meta:
        model = TourFeedback
        fields = ["rating", "liked", "concerns", "likely_to_join"]
        labels = {
            "liked": "What did you like?",
            "concerns": "What holds you back?",
            "likely_to_join": "How likely are you to join, from 0 to 10?",
        }
        widgets = {
            "liked": forms.Textarea(attrs={"rows": 3}),
            "concerns": forms.Textarea(attrs={"rows": 3}),
            "likely_to_join": forms.NumberInput(attrs={"min": 0, "max": 10}),
        }

    def clean_rating(self):
        rating = self.cleaned_data["rating"]
        if not 1 <= rating <= 5:
            raise ValidationError("Give between 1 and 5.")
        return rating


class TourManageFilterForm(forms.Form):
    when = forms.ChoiceField(
        required=False,
        label="Show",
        choices=[("", "Upcoming"), ("open", "Waiting for a result"), ("past", "Past")],
    )
    q = forms.CharField(
        required=False,
        label="Visitor or reference",
        widget=forms.TextInput(attrs={"type": "search"}),
    )

    def filter_queryset(self, slots):
        """Slots of the chosen period; the search looks at their bookings."""
        self.is_valid()
        data, now = self.cleaned_data, timezone.now()
        if data.get("when") == "past":
            slots = slots.filter(starts_at__lte=now).order_by("-starts_at")
        elif data.get("when") == "open":
            slots = slots.filter(
                starts_at__lte=now, bookings__status__in=["BOOKED", "CONFIRMED"]
            ).order_by("-starts_at")
        else:
            slots = slots.filter(starts_at__gt=now)
        if data.get("q"):
            word = data["q"].strip()
            slots = slots.filter(
                Q(bookings__name__icontains=word)
                | Q(bookings__phone__icontains=word)
                | Q(bookings__reference_code__iexact=word)
            )
        return slots.distinct()
