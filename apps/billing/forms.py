from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.models import Branch
from apps.core.utils import format_inr

from . import services
from .models import MembershipPlan, Payment, Refund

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
            if choice[0] not in Payment.IN_WINDOW_ONLY
            and (at_desk or choice[0] != Payment.Method.CASH)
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


class RefundForm(forms.ModelForm):
    """Staff choose everything. A member only says why, the site works out the amount."""

    MEMBER_REASONS = ("DUPLICATE", "NOT_STARTED", "MEDICAL", "GOODS_RETURNED", "OTHER")

    class Meta:
        model = Refund
        fields = ["amount", "reason", "note", "method", "end_product", "ends_on"]
        labels = {
            "amount": "Amount in rupees",
            "note": "What happened?",
            "method": "How does the money go back?",
            "end_product": "End what was bought",
            "ends_on": "Last day of the membership",
        }
        help_texts = {"ends_on": "Leave it empty to end it today."}
        widgets = {
            "note": forms.Textarea(attrs={"rows": 3}),
            "method": forms.RadioSelect,
            "ends_on": date_input(),
        }

    def __init__(self, *args, payment, user, **kwargs):
        from . import refunds

        super().__init__(*args, **kwargs)
        self.payment, self.most = payment, refunds.refundable_amount(payment)
        self.suggested, self.explanation = refunds.suggested_refund(payment)
        choose = ("", "Choose a reason")
        self.fields["reason"].choices = [choose, *Refund.Reason.choices]
        if user.role == "MEMBER":
            for name in ("amount", "method", "end_product", "ends_on"):
                del self.fields[name]
            self.fields["reason"].choices = [choose] + [
                choice
                for choice in Refund.Reason.choices
                if choice[0] in self.MEMBER_REASONS
            ]
            return
        self.initial.setdefault("amount", self.suggested or None)
        self.initial["method"] = refunds.default_method(payment)
        self.fields["amount"].help_text = (
            f"{self.explanation} At most {format_inr(self.most)}."
        )
        self.fields["method"].choices = [
            choice
            for choice in Refund.Method.choices
            if (choice[0] != "ORIGINAL" or payment.gateway_payment_id)
            and (choice[0] != "WALLET" or payment.member_id)
        ]
        self.fields["end_product"].help_text = {
            "MEMBERSHIP": "Untick it when the member keeps the membership.",
            "CLASS_PACK": "Removes the credits that are not used.",
            "PT": "Cancels the sessions that are still open.",
            "STORE": "Tick it when the goods are back. They go into the stock again.",
        }.get(payment.purpose, "")
        if payment.purpose != Payment.Purpose.MEMBERSHIP:
            del self.fields["ends_on"]
        if payment.purpose == Payment.Purpose.TRANSFER:
            del self.fields["end_product"]

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount > self.most:
            raise ValidationError(f"Enter an amount up to {format_inr(self.most)}.")
        return amount

    def clean_ends_on(self):
        day = self.cleaned_data["ends_on"]
        if day and day < timezone.localdate():
            raise ValidationError("Choose today or a later day.")
        return day
