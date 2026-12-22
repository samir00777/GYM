from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.models import Branch
from apps.core.utils import format_inr

from . import services
from .models import MembershipPlan, Payment

LATEST_START = timedelta(days=400)


def date_input():
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class PlanChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, plan):
        return f"{plan.name}, {format_inr(plan.price_with_gst())}"


class CheckoutForm(forms.Form):
    """Buys a plan. With a class pack only the payment method is asked."""

    plan = PlanChoiceField(queryset=MembershipPlan.objects.none(), empty_label=None)
    branch = forms.ModelChoiceField(
        queryset=Branch.objects.all(), label="Home branch", empty_label=None
    )
    start_date = forms.DateField(widget=date_input())
    coupon_code = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    method = forms.ChoiceField(label="Pay with", widget=forms.RadioSelect)

    def __init__(self, *args, member, at_desk=False, pack=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member
        self.fields["method"].choices = [
            choice
            for choice in Payment.Method.choices
            if at_desk or choice[0] != Payment.Method.CASH
        ]
        if pack:
            for name in ("plan", "branch", "start_date", "coupon_code"):
                del self.fields[name]
            return
        self.earliest = services.next_start_date(member)
        self.fields["plan"].queryset = MembershipPlan.objects.filter(is_active=True)
        self.fields["start_date"].widget.attrs["min"] = self.earliest.isoformat()

    def clean_start_date(self):
        start = self.cleaned_data["start_date"]
        if start < self.earliest:
            raise ValidationError(
                f"Choose {self.earliest:%d %b %Y} or later."
                if self.earliest == timezone.localdate()
                else f"Your current membership comes first. Choose "
                f"{self.earliest:%d %b %Y} or later."
            )
        if start > self.earliest + LATEST_START:
            raise ValidationError("Choose a start within the next year.")
        return start

    def clean_coupon_code(self):
        coupon = services.find_coupon(
            self.cleaned_data["coupon_code"], self.cleaned_data.get("plan")
        )
        return coupon.code if coupon else ""


class FreezeForm(forms.Form):
    start_date = forms.DateField(label="Freeze from", widget=date_input())
    days = forms.IntegerField(min_value=1, label="Number of days")

    def __init__(self, *args, subscription, **kwargs):
        super().__init__(*args, **kwargs)
        self.subscription = subscription
        plan = subscription.plan
        self.days_left = max(
            0, plan.freeze_days_allowed - subscription.freeze_days_used
        )
        self.fields["days"].widget.attrs["max"] = self.days_left
        self.fields["days"].help_text = f"You can use {self.days_left} more days."
        self.fields["start_date"].widget.attrs.update(
            min=timezone.localdate().isoformat(), max=subscription.end_date.isoformat()
        )

    def clean(self):
        data = super().clean()
        start, days = data.get("start_date"), data.get("days")
        if start and start < timezone.localdate():
            self.add_error("start_date", "A freeze starts today or later.")
        elif start and start > self.subscription.end_date:
            self.add_error("start_date", "Your membership has ended by then.")
        if days and days > self.days_left:
            self.add_error(
                "days", f"You have {self.days_left} freeze days left on this plan."
            )
        return data


class TransferForm(forms.Form):
    to_email = forms.EmailField(
        label="Email address of the new owner",
        help_text="They need a GainzFit account and no membership of their own.",
    )

    def __init__(self, *args, subscription, **kwargs):
        super().__init__(*args, **kwargs)
        self.subscription = subscription

    def clean_to_email(self):
        target = services.check_transfer(
            self.subscription, self.cleaned_data["to_email"]
        )
        return target.user.email


class CancelForm(forms.Form):
    reason = forms.CharField(
        max_length=300,
        label="Why are you leaving?",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    confirm = forms.BooleanField(
        required=False, label="I understand that my access ends today"
    )

    def clean_confirm(self):
        if not self.cleaned_data["confirm"]:
            raise ValidationError("Tick the box to cancel the membership.")
        return True


class CoveredMemberForm(forms.Form):
    """Adds someone to a couple, family or corporate plan."""

    email = forms.EmailField(label="Email address of their account")
