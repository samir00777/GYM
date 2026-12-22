from django import forms

from .models import NotificationPreference


class NotificationPreferenceForm(forms.ModelForm):
    class Meta:
        model = NotificationPreference
        fields = ["email_on", "sms_on", "whatsapp_on", "quiet_start", "quiet_end"]
        labels = {
            "email_on": "Send me emails",
            "sms_on": "Send me SMS",
            "whatsapp_on": "Send me WhatsApp messages",
            "quiet_start": "Quiet hours start",
            "quiet_end": "Quiet hours end",
        }
        help_texts = {
            "quiet_end": "No SMS or WhatsApp between these times. "
            "Emails and messages in the app still arrive.",
        }
        widgets = {
            "quiet_start": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "quiet_end": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def clean(self):
        data = super().clean()
        start, end = data.get("quiet_start"), data.get("quiet_end")
        if "quiet_start" not in self.errors and "quiet_end" not in self.errors:
            if bool(start) != bool(end):
                missing = "quiet_end" if start else "quiet_start"
                self.add_error(missing, "Fill in both times, or leave both empty.")
            elif start and start == end:
                self.add_error(
                    "quiet_end", "Choose an end that differs from the start."
                )
        if (data.get("sms_on") or data.get("whatsapp_on")) and not (
            self.instance.user.phone
        ):
            raise forms.ValidationError(
                "Add your phone number to your profile before you turn on SMS or WhatsApp."
            )
        return data
