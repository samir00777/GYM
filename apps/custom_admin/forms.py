from django import forms

from apps.administration.forms import ReportFilterForm
from apps.billing.models import Payment

from .models import Task


class SalesFilterForm(ReportFilterForm):
    """Dates and branch of the reports, plus what was sold and how it was paid."""

    purpose = forms.ChoiceField(
        label="What",
        choices=[("", "Everything"), *Payment.Purpose.choices],
        required=False,
    )
    method = forms.ChoiceField(
        label="Paid by",
        choices=[("", "All ways"), *Payment.Method.choices],
        required=False,
    )

    def narrow(self, payments, prefix=""):
        """Keep only the chosen kind and way to pay. Needs a valid form."""
        chosen = {
            f"{prefix}{name}": self.cleaned_data[name]
            for name in ("purpose", "method")
            if self.cleaned_data[name]
        }
        return payments.filter(**chosen)


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ["title"]
