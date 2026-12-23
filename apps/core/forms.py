from django import forms
from django.core import signing
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import ContactMessage
from .utils import clean_indian_phone


class ListField(forms.ModelMultipleChoiceField):
    """Pick several records. An id longer than any real one is a wrong choice, not a
    crash in the database."""

    def _check_values(self, value):
        for pk in value:
            if len(str(pk)) > 18:
                raise ValidationError(
                    self.error_messages["invalid_pk_value"],
                    code="invalid_pk_value",
                    params={"pk": f"{str(pk)[:18]}..."},
                )
        return super()._check_values(value)


FORM_SALT = "form-opened"
FASTEST_PERSON = 3  # seconds
STAMP_LIFE = 24 * 3600


def form_stamp(seconds_ago: int = 0) -> str:
    """A signed note of when a form was opened."""
    opened = timezone.now().timestamp() - seconds_ago
    return signing.dumps(round(opened, 1), salt=FORM_SALT)


class OpenedMixin(forms.Form):
    """Refuses a public form that comes back faster than a person can type.

    Programs that send forms without opening the page have no valid stamp at all.
    """

    opened = forms.CharField(
        required=False, widget=forms.HiddenInput, initial=form_stamp
    )

    def clean(self):
        data = super().clean()
        try:
            opened = signing.loads(
                self.data.get(self.add_prefix("opened"), ""), salt=FORM_SALT
            )
            age = timezone.now().timestamp() - opened
        except (signing.BadSignature, TypeError, ValueError):
            age = -1
        if not FASTEST_PERSON <= age <= STAMP_LIFE:
            # The page comes back with a new stamp, so a person only presses once more.
            self.data = self.data.copy()
            self.data[self.add_prefix("opened")] = form_stamp()
            raise ValidationError(
                "Please check your details and press the button once more.",
                code="opened",
            )
        return data


class HoneypotMixin(OpenedMixin):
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


class OffersMixin(forms.Form):
    """The box for offers is separate and never ticked in advance."""

    offers = forms.BooleanField(
        required=False,
        label="Send me offers and news by email too. I can stop this at any time.",
    )

    def clean(self):
        data = super().clean()
        if self.cleaned_data.get("offers") and not self.cleaned_data.get("email"):
            if "email" not in self.errors:
                self.add_error("email", "We need your email to send you offers.")
        return data


class ContactForm(OpenedMixin, forms.ModelForm):
    # Hidden from people; only spam bots fill it in.
    website = forms.CharField(required=False, label="Leave this empty")

    class Meta:
        model = ContactMessage
        fields = ["topic", "branch", "name", "email", "phone", "message"]
        labels = {"topic": "What is it about?"}
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"})
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].empty_label = "All branches"
        self.fields["phone"].help_text = "If you prefer a call."

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        return clean_indian_phone(phone) if phone else ""
