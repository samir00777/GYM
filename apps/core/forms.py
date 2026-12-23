from django import forms
from django.core.exceptions import ValidationError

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


class ContactForm(forms.ModelForm):
    # Hidden from people; only spam bots fill it in.
    website = forms.CharField(required=False, label="Leave this empty")

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "phone", "message"]
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"})
        }

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        return clean_indian_phone(phone) if phone else ""
