"""The dummy provider itself: what Razorpay's servers do, without any money.

create_order, order_payments and create_refund answer the site. They return the same
words as Razorpay's API. start_payment and finish_payment answer the payment window.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from . import catalog
from .models import DemoOrder, DemoPayment, DemoRefund

Method, Status = DemoPayment.Method, DemoPayment.Status

PAYMENT_LIFETIME = timedelta(minutes=15)
CANCELLED = "The payment was cancelled."
TIMED_OUT = "The payment took too long."
REFUSED = "The bank refused the payment."
WRONG_OTP = "The OTP was not right, so the bank refused the payment."


class DemoError(Exception):
    """The provider says no. field names the input that is wrong."""

    def __init__(self, description: str, field: str = "", *, is_paid: bool = False):
        super().__init__(description)
        self.description, self.field, self.is_paid = description, field, is_paid


# What the site asks


def create_order(amount: int, currency: str = "INR", receipt: str = "") -> dict:
    if amount < 100:
        raise DemoError("The amount must be at least ₹1.")
    order = DemoOrder.objects.create(amount=amount, currency=currency, receipt=receipt)
    return {
        "id": order.order_id,
        "entity": "order",
        "amount": order.amount,
        "currency": order.currency,
        "receipt": order.receipt,
        "status": order.status,
    }


def order_payments(order_id: str) -> dict:
    """Every try to pay this order, the newest first."""
    tries = DemoPayment.objects.filter(order__order_id=order_id)
    # Somebody closed the browser in the middle: nobody will finish this one.
    tries.filter(
        status=Status.CREATED, created_at__lt=timezone.now() - PAYMENT_LIFETIME
    ).update(status=Status.FAILED, error=TIMED_OUT)
    items = [payment_entity(payment) for payment in tries.select_related("order")]
    return {"entity": "collection", "count": len(items), "items": items}


def payment_entity(payment: DemoPayment) -> dict:
    return {
        "id": payment.payment_id,
        "entity": "payment",
        "order_id": payment.order.order_id,
        "amount": payment.order.amount,
        "currency": payment.order.currency,
        "method": payment.method,
        "status": payment.status,
        "error_description": payment.error or None,
    }


@transaction.atomic
def create_refund(payment_id: str, amount: int, receipt: str) -> dict:
    refund = DemoRefund.objects.filter(receipt=receipt).first()
    if refund is None:
        payment = (
            DemoPayment.objects.select_related("order")
            .filter(payment_id=payment_id)
            .first()
        )
        if payment is None:
            raise DemoError("The id of the payment does not exist.")
        back = payment.refunds.aggregate(sum=Sum("amount"))["sum"] or 0
        left = payment.order.amount - back
        if payment.status != Status.CAPTURED or not 0 < amount <= left:
            raise DemoError("The refund is more than what is left of the payment.")
        refund = payment.refunds.create(amount=amount, receipt=receipt)
        if amount == left:
            payment.status = Status.REFUNDED
            payment.save(update_fields=["status", "updated_at"])
    return {
        "id": refund.refund_id,
        "entity": "refund",
        "payment_id": refund.payment.payment_id,
        "amount": refund.amount,
        "receipt": refund.receipt,
        "status": "processed",
    }


# What the payment window asks


@transaction.atomic
def start_payment(order_id: str, method: str, data) -> DemoPayment:
    """Begin a try. data is what the person chose in the window."""
    order = DemoOrder.objects.filter(order_id=order_id).first()
    if order is None:
        raise DemoError("This order does not exist.")
    if order.status == DemoOrder.Status.PAID:
        raise DemoError("This order is already paid.", is_paid=True)
    detail = _read_choice(method, data)
    # A person can only be in one try at a time.
    order.payments.filter(status=Status.CREATED).update(
        status=Status.FAILED, error=CANCELLED
    )
    order.status = DemoOrder.Status.ATTEMPTED
    order.save(update_fields=["status", "updated_at"])
    return order.payments.create(method=method, detail=detail)


def next_step(payment: DemoPayment) -> str:
    """The screen that comes now: otp, bank, approve (in the app) or collect (wait)."""
    if payment.method in (Method.CARD, Method.EMI, Method.PAY_LATER):
        return "otp"
    if payment.method in (Method.NETBANKING, Method.WALLET):
        return "bank"
    return "collect" if "@" in payment.detail else "approve"


@transaction.atomic
def finish_payment(payment: DemoPayment, answer: str) -> DemoPayment:
    """End a try. answer is the OTP, or success, failure or cancel.

    The first answer counts. Sending another one later changes nothing.
    """
    payment = DemoPayment.objects.select_related("order").get(pk=payment.pk)
    if payment.status != Status.CREATED:
        return payment
    payment.error = _why_refused(payment, answer.strip())
    payment.status = Status.FAILED if payment.error else Status.CAPTURED
    payment.save(update_fields=["status", "error", "updated_at"])
    if payment.status == Status.CAPTURED:
        payment.order.status = DemoOrder.Status.PAID
        payment.order.save(update_fields=["status", "updated_at"])
    return payment


def _why_refused(payment: DemoPayment, answer: str) -> str:
    """Empty when the payment works. The rules are those of Razorpay's test mode."""
    if answer == "cancel":
        return CANCELLED
    if payment.created_at < timezone.now() - PAYMENT_LIFETIME:
        return TIMED_OUT
    step = next_step(payment)
    if step == "otp":  # 4 to 10 digits work, fewer do not.
        is_right = answer.isascii() and answer.isdigit() and 4 <= len(answer) <= 10
        return "" if is_right else WRONG_OTP
    if step == "collect":
        return "" if payment.detail == catalog.UPI_SUCCESS else REFUSED
    return "" if answer == "success" else REFUSED


def _read_choice(method: str, data) -> str:
    """Check what the person chose. Returns the text to store, never a card number."""
    if method == Method.UPI:
        return _read_upi(data)
    if method == Method.CARD:
        return _read_card(data)
    if method == Method.EMI:
        bank = _one_of(catalog.EMI_BANKS, data.get("bank"), "bank", "Choose a bank.")
        months = _one_of(
            [str(months) for months in catalog.EMI_MONTHS],
            data.get("months"),
            "months",
            "Choose how many months.",
        )
        return f"{bank}, {months} months, {_read_card(data)}"
    if method == Method.NETBANKING:
        return _one_of(catalog.BANKS, data.get("bank"), "bank", "Choose a bank.")
    if method == Method.WALLET:
        return _one_of(
            catalog.WALLETS, data.get("wallet"), "wallet", "Choose a wallet."
        )
    if method == Method.PAY_LATER:
        return _one_of(
            catalog.PAY_LATER, data.get("provider"), "provider", "Choose a service."
        )
    raise DemoError("Choose a way to pay.")


def _one_of(choices, value, field: str, problem: str) -> str:
    if value not in choices:
        raise DemoError(problem, field)
    return value


def _read_upi(data) -> str:
    app = data.get("app")
    if app:
        choices = (*catalog.UPI_APPS, catalog.QR_CODE)
        return _one_of(choices, app, "app", "Choose a UPI app.")
    vpa = (data.get("vpa") or "").strip().lower()
    if vpa not in (catalog.UPI_SUCCESS, catalog.UPI_FAILURE):
        raise DemoError(
            f"This is a test. Use {catalog.UPI_SUCCESS} or {catalog.UPI_FAILURE}.",
            "vpa",
        )
    return vpa


def _read_card(data) -> str:
    number = (data.get("number") or "").replace(" ", "")
    network = catalog.TEST_CARDS.get(number)
    if network is None:
        raise DemoError("Only the test cards work here. Use one of them.", "number")
    return f"{network} card ending {number[-4:]}"
