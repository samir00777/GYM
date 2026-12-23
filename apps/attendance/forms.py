from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

from apps.core import ratelimit

from . import services
from .models import KioskDevice

PIN_FORMAT = RegexValidator(r"^\d{4,6}$", "A PIN has 4 to 6 digits.")
EASY_PINS = "0123456789 9876543210"


def pin_input():
    return forms.PasswordInput(
        attrs={"inputmode": "numeric", "autocomplete": "off", "maxlength": 6}
    )


class PINCheckInForm(forms.Form):
    """The kiosk. After a valid form, cleaned_data["member"] is the member."""

    member_code = forms.CharField(
        max_length=12,
        label="Member number",
        help_text="The digits of your member code: 123 for GF-000123.",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    pin = forms.CharField(label="PIN", validators=[PIN_FORMAT], widget=pin_input())

    def clean(self):
        data = super().clean()
        if data.get("member_code") and data.get("pin"):
            data["member"] = services.member_for_pin(data["member_code"], data["pin"])
        return data


class ManualCheckInForm(forms.Form):
    member_code = forms.CharField(
        max_length=20,
        label="Member code or trial pass code",
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "placeholder": "GF-000123"}
        ),
    )

    def clean_member_code(self):
        code = services.normalise_code(self.cleaned_data["member_code"])
        is_trial = code.startswith(services.TRIAL_PREFIX)
        if not is_trial and services.find_member(code) is None:
            raise ValidationError("No member has this code. Check the digits.")
        return code


class SetPINForm(forms.Form):
    """A member chooses the PIN for the kiosk."""

    pin = forms.CharField(
        label="New PIN",
        validators=[PIN_FORMAT],
        widget=pin_input(),
        help_text="4 to 6 digits",
    )
    repeat = forms.CharField(label="Repeat the PIN", widget=pin_input())

    def clean_pin(self):
        pin = self.cleaned_data["pin"]
        if len(set(pin)) == 1 or pin in EASY_PINS:
            raise ValidationError("This PIN is too easy to guess. Choose another one.")
        return pin

    def clean(self):
        data = super().clean()
        if data.get("pin") and data["pin"] != data.get("repeat"):
            self.add_error("repeat", "The two PINs are not the same.")
        return data


class KioskPairForm(forms.Form):
    """The code from the manager. A valid form has the device and its cookie text."""

    code = forms.CharField(
        max_length=12,
        label="Code",
        help_text="A manager makes it under Kiosks. It is valid for 10 minutes.",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "off",
                "autocapitalize": "characters",
                "spellcheck": "false",
                "placeholder": "ABCD-2345",
            }
        ),
    )

    def __init__(self, *args, address, **kwargs):
        super().__init__(*args, **kwargs)
        self.address = address

    def clean_code(self):
        if ratelimit.is_blocked("kiosk-pair", self.address):
            raise ValidationError("Too many wrong codes. Try again in an hour.")
        try:
            return services.pair_kiosk(self.cleaned_data["code"])
        except ValidationError:
            ratelimit.hit("kiosk-pair", self.address, 10, 3600)
            raise


class KioskDeviceForm(forms.ModelForm):
    class Meta:
        model = KioskDevice
        fields = ["name", "branch"]
        labels = {"name": "Name of the tablet"}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if user.role != "ADMIN":
            del self.fields["branch"]
