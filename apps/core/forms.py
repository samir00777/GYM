from django import forms

from .models import ContactMessage
from .utils import clean_indian_phone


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
