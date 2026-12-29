"""The records of the dummy provider. The site's own records are in apps/billing."""

import secrets
import string
from functools import partial

from django.db import models

from apps.core.models import TimeStampedModel

LETTERS = string.ascii_letters + string.digits


def new_id(kind: str) -> str:
    """An id that looks like one of Razorpay: order_ and 14 letters or digits."""
    return f"{kind}_{''.join(secrets.choice(LETTERS) for _ in range(14))}"


new_order_id = partial(new_id, "order")
new_payment_id = partial(new_id, "pay")
new_refund_id = partial(new_id, "rfnd")


class DemoOrder(TimeStampedModel):
    """What has to be paid. One order can have many tries, and one that works."""

    class Status(models.TextChoices):
        CREATED = "created", "Created"
        ATTEMPTED = "attempted", "Tried"
        PAID = "paid", "Paid"

    order_id = models.CharField(max_length=40, unique=True, default=new_order_id)
    amount = models.PositiveBigIntegerField(help_text="In paise: 100 is one rupee")
    currency = models.CharField(max_length=3, default="INR")
    receipt = models.CharField(max_length=40, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.CREATED
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "dummy order"

    def __str__(self):
        return self.order_id

    @property
    def rupees(self):
        return self.amount / 100


class DemoPayment(TimeStampedModel):
    """One try to pay an order."""

    class Method(models.TextChoices):
        UPI = "upi", "UPI"
        CARD = "card", "Card"
        NETBANKING = "netbanking", "Net banking"
        WALLET = "wallet", "Wallet"
        EMI = "emi", "EMI"
        PAY_LATER = "paylater", "Pay later"

    class Status(models.TextChoices):
        CREATED = "created", "Waiting"
        CAPTURED = "captured", "Paid"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    payment_id = models.CharField(max_length=40, unique=True, default=new_payment_id)
    order = models.ForeignKey(
        DemoOrder, on_delete=models.CASCADE, related_name="payments"
    )
    method = models.CharField(max_length=10, choices=Method.choices)
    detail = models.CharField(
        max_length=80,
        help_text="Bank, app or the last 4 digits. A full card number is never stored.",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.CREATED
    )
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "dummy payment"

    def __str__(self):
        return self.payment_id


class DemoRefund(TimeStampedModel):
    refund_id = models.CharField(max_length=40, unique=True, default=new_refund_id)
    payment = models.ForeignKey(
        DemoPayment, on_delete=models.CASCADE, related_name="refunds"
    )
    amount = models.PositiveBigIntegerField(help_text="In paise: 100 is one rupee")
    # The site's own name for the refund. Asking twice with it pays back only once.
    receipt = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "dummy refund"

    def __str__(self):
        return self.refund_id
