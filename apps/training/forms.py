from itertools import groupby

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.core.utils import validate_document

from . import services
from .models import (
    ClientAssignment,
    CoachCheckIn,
    Message,
    PTSession,
    SessionNote,
)

SCORES = [(number, str(number)) for number in range(1, 6)]
SLOT_FORMAT = "%Y-%m-%dT%H:%M"


class SessionRequestForm(forms.ModelForm):
    """Offers the open times of the trainer; any other free time is accepted too."""

    starts_at = forms.DateTimeField(
        label="Day and time",
        widget=forms.Select,
        input_formats=[SLOT_FORMAT],
        error_messages={"required": "Choose a time."},
    )

    class Meta:
        model = PTSession
        fields = ["starts_at"]

    def __init__(self, *args, purchase, **kwargs):
        super().__init__(*args, **kwargs)
        self.purchase = purchase
        self.slots = [
            timezone.localtime(slot) for slot in services.open_slots(purchase)
        ]
        self.fields["starts_at"].widget.choices = [
            (
                f"{day:%A %d %B}",
                [(slot.strftime(SLOT_FORMAT), f"{slot:%I:%M %p}") for slot in slots],
            )
            for day, slots in groupby(self.slots, key=lambda slot: slot.date())
        ]

    def clean_starts_at(self):
        starts_at = self.cleaned_data["starts_at"]
        services.check_booking(self.purchase, starts_at)
        return starts_at


class SessionNoteForm(forms.ModelForm):
    """The trainer writes the notes, the member rates the session."""

    member_rating = forms.TypedChoiceField(
        label="How was the session?",
        choices=[(5, "5, very good"), (4, "4"), (3, "3"), (2, "2"), (1, "1, poor")],
        coerce=int,
        widget=forms.RadioSelect,
    )

    class Meta:
        model = SessionNote
        fields = ["summary", "exercises_done", "next_focus", "member_rating"]
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 4}),
            "exercises_done": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {"next_focus": "Focus for next time"}

    def __init__(self, *args, session, by_member=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.session = session
        names = ["summary", "exercises_done", "next_focus"]
        for name in names if by_member else ["member_rating"]:
            del self.fields[name]

    def clean(self):
        data = super().clean()
        if self.session.status != PTSession.Status.COMPLETED:
            raise ValidationError("Complete the session first.")
        return data


class AssignmentForm(forms.ModelForm):
    class Meta:
        model = ClientAssignment
        fields = ["program", "meal_plan"]
        labels = {"meal_plan": "Meal plan"}
        help_texts = {"program": "A new program starts today and replaces the old one."}

    def __init__(self, *args, trainer, member, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program"].queryset = self.fields["program"].queryset.filter(
            Q(is_published=True, generated_for=None)
            | Q(author=trainer.user)
            | Q(generated_for=member)
        )
        self.fields["meal_plan"].queryset = self.fields["meal_plan"].queryset.filter(
            Q(is_published=True) | Q(author=trainer.user)
        )

    def clean(self):
        data = super().clean()
        if not self.errors and not data.get("program") and not data.get("meal_plan"):
            raise ValidationError("Choose a program, a meal plan or both.")
        return data


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ["text", "attachment"]
        widgets = {"text": forms.Textarea(attrs={"rows": 2})}
        labels = {"text": "Message", "attachment": "File"}
        help_texts = {"attachment": "PDF, JPG or PNG"}

    def clean_attachment(self):
        attachment = self.cleaned_data.get("attachment")
        return validate_document(attachment) if attachment else attachment

    def clean(self):
        data = super().clean()
        text = (data.get("text") or "").strip()
        if not self.errors and not text and not data.get("attachment"):
            raise ValidationError("Write a message or add a file.")
        data["text"] = text
        return data


class CoachCheckInForm(forms.ModelForm):
    class Meta:
        model = CoachCheckIn
        fields = [
            "trainer",
            "weight_kg",
            "energy",
            "sleep_hours",
            "adherence",
            "notes",
        ]
        labels = {
            "weight_kg": "Weight in kg",
            "sleep_hours": "Average sleep in hours",
            "adherence": "Plan followed, in percent",
        }
        widgets = {
            "energy": forms.Select(choices=SCORES),
            "weight_kg": forms.NumberInput(attrs={"step": "0.1", "min": 20}),
            "sleep_hours": forms.NumberInput(attrs={"step": "0.5", "min": 0}),
            "adherence": forms.NumberInput(attrs={"min": 0, "max": 100}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, member, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member
        trainers = services.trainers_of(member)
        self.fields["trainer"].queryset = trainers
        self.fields["trainer"].empty_label = None
        if len(trainers) == 1:
            self.fields["trainer"].initial = trainers[0]
            self.fields["trainer"].widget = self.fields["trainer"].hidden_widget()

    def clean(self):
        data = super().clean()
        weight, sleep = data.get("weight_kg"), data.get("sleep_hours")
        if weight is not None and not 20 <= weight <= 400:
            self.add_error("weight_kg", "Enter a weight between 20 and 400 kg.")
        if sleep is not None and not 0 <= sleep <= 24:
            self.add_error("sleep_hours", "Enter between 0 and 24 hours.")
        trainer = data.get("trainer")
        if (
            trainer
            and CoachCheckIn.objects.filter(
                member=self.member, trainer=trainer, week_start=services.week_start()
            ).exists()
        ):
            raise ValidationError(
                f"You already sent this week's check-in to {trainer}. "
                "The next one opens on Monday."
            )
        return data


class CheckInReplyForm(forms.ModelForm):
    """The trainer's answer to a weekly check-in."""

    class Meta:
        model = CoachCheckIn
        fields = ["trainer_reply"]
        labels = {"trainer_reply": "Your reply"}
        widgets = {"trainer_reply": forms.Textarea(attrs={"rows": 2})}

    def clean_trainer_reply(self):
        reply = self.cleaned_data["trainer_reply"].strip()
        if not reply:
            raise ValidationError("Write a reply first.")
        return reply
