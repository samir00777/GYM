"""Messages from the payment provider, and the search for payments that got lost."""

import json
import logging
from collections import Counter
from datetime import timedelta
from hashlib import sha256

from django.db import transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from apps.core.utils import format_inr

from . import refunds
from .gateways import GatewayEvent, PaymentGateway, ProviderRefund
from .models import Payment, WebhookEvent, money
from .services import (
    GATEWAYS,
    PAY_PAGE_LIFETIME,
    _deliver,
    check_payment,
    confirm_payment,
    fail_payment,
    flag_payment,
    get_gateway,
)

logger = logging.getLogger(__name__)

ASK_AFTER, ASK_UNTIL = timedelta(minutes=10), timedelta(days=3)
KEEP_EVENTS = timedelta(days=90)
MOST_TRIES = 20
# After so many questions without an answer in a row, the provider is down.
MOST_SILENCE = 3


def handle_webhook(gateway: PaymentGateway, raw_body: bytes, event_id: str) -> bool:
    """Save a message whose signature is right, then use it once.

    False asks the provider to send it again.
    """
    payload = json.loads(raw_body)
    event, _ = WebhookEvent.objects.get_or_create(
        gateway=gateway.name,
        event_id=(event_id or sha256(raw_body).hexdigest())[:100],
        defaults={
            "event_type": str(payload.get("event", ""))[:60],
            "payload": payload,
            "signature_ok": True,
        },
    )
    return bool(event.processed_at) or process_event(event)


def process_event(event: WebhookEvent) -> bool:
    event.attempts += 1
    try:
        with transaction.atomic():
            note = _use(GATEWAYS[event.gateway]().parse_webhook(event.payload), event)
    except Exception as error:
        logger.exception("Webhook event %s failed", event.pk)
        event.error = f"{type(error).__name__}: {error}"[:300]
        event.save()
        return False
    event.mark_processed(note)
    return True


def _use(message: GatewayEvent, event: WebhookEvent) -> str:
    """Do what the message says. Returns a note when there was nothing to do."""
    if not message.kind:
        return "Not needed here."
    payment = _find_payment(message, event.gateway)
    if payment is None:
        return "No payment here has this order."
    if message.kind == "paid":
        confirm_payment(payment, paid=message.payment)
    elif message.kind == "failed":
        fail_payment(payment, message.payment.error)
    elif message.kind == "refund":
        _use_refund(payment, message.refund)
    elif message.kind == "dispute":
        _use_dispute(payment, message.dispute)
    return ""


def _find_payment(message: GatewayEvent, gateway: str) -> Payment | None:
    ours = Payment.objects.filter(gateway=gateway)
    if message.kind in ("paid", "failed"):
        order_id = message.payment.order_id if message.payment else ""
        return ours.filter(gateway_order_id=order_id).first() if order_id else None
    paid_with = message.payment.id if message.payment else ""
    if message.refund:
        paid_with = message.refund.payment_id
    return ours.filter(gateway_payment_id=paid_with).first() if paid_with else None


def _use_refund(payment: Payment, report: ProviderRefund) -> None:
    # Our own name for it, because the report can be faster than the answer to our call.
    known = next(
        (
            refund
            for refund in payment.refunds.all()
            if report.id == refund.gateway_refund_id
            or report.reference == refund.reference
        ),
        None,
    )
    if known and report.status == "failed":
        refunds.fail_refund(known, "The provider could not pay it back.")
    elif known:
        refunds.complete_refund(known)
    elif report.status == "processed":
        note = f"{format_inr(report.amount)} went back in the provider's dashboard."
        refunds.record_outside_refund(payment, report.amount, note, report.id)


def _use_dispute(payment: Payment, state: str) -> None:
    """The member asked the bank for the money back. What was bought stays until the end."""
    if state in ("won", "closed"):
        status = (
            Payment.Status.PARTLY_REFUNDED
            if payment.refunded_amount
            else Payment.Status.PAID
        )
        Payment.objects.filter(pk=payment.pk, status=Payment.Status.DISPUTED).update(
            status=status, needs_check=False, failure_reason=""
        )
        return
    if state == "lost":
        left = payment.amount - payment.refunded_amount
        note = "The dispute is lost, the provider took the money back."
        refunds.record_outside_refund(payment, left, note)
        return
    Payment.objects.filter(pk=payment.pk, status__in=Payment.MONEY_IN).update(
        status=Payment.Status.DISPUTED
    )
    flag_payment(
        payment,
        "The member disputes this payment. Answer in the provider's dashboard.",
    )


# Work of the reconcile_payments command


def reconcile_open_payments() -> Counter:
    """Ask the provider about open payments, and finish what was left half done."""
    now, count, silence = timezone.now(), Counter(), 0
    for event in WebhookEvent.objects.filter(
        processed_at=None, attempts__lt=MOST_TRIES
    ).order_by("received_at"):
        count["events"] += process_event(event)

    paid = Payment.objects.filter(status__in=Payment.MONEY_IN, fulfilled_at=None)
    for payment in paid.filter(paid_at__gte=now - ASK_UNTIL):
        _deliver(payment)
        payment.refresh_from_db()
        count["delivered"] += payment.fulfilled_at is not None
    count["refunds"] = refunds.send_waiting_refunds()

    waiting = Payment.objects.filter(
        gateway=get_gateway().name,
        status__in=[Payment.Status.CREATED, Payment.Status.FAILED],
        created_at__range=(now - ASK_UNTIL, now - ASK_AFTER),
        needs_check=False,
    ).exclude(gateway_order_id="")
    for payment in waiting.select_related("member__user"):
        was_open = payment.status == Payment.Status.CREATED
        too_old = payment.created_at < now - PAY_PAGE_LIFETIME
        if not was_open and too_old:
            continue
        state = check_payment(payment)
        count["asked"] += 1
        count[state] += 1
        if state == "failed" and was_open:
            _tell_not_paid(payment)
        elif state == "open" and too_old:
            fail_payment(payment, "Nobody paid it.")
        silence = silence + 1 if state == "unknown" else 0
        if silence == MOST_SILENCE:
            break
    WebhookEvent.objects.filter(received_at__lt=now - KEEP_EVENTS).delete()
    return count


def _tell_not_paid(payment: Payment) -> None:
    from apps.notifications.services import notify

    if payment.member:
        notify(
            payment.member.user,
            "Your payment did not go through",
            "No money was taken. If your bank shows a debit, it comes back by itself.",
            reverse("billing:success", args=[payment.pk]),
            "MEMBERSHIP",
        )


def write_daily_summary(day=None) -> bool:
    """One line in the audit log about the payments of a day, by default yesterday."""
    from apps.administration.models import AuditLog
    from apps.administration.services import log_action

    day = day or timezone.localdate() - timedelta(days=1)
    name = "Payments of the day"
    if AuditLog.objects.filter(model_name=name, object_id=str(day)).exists():
        return False
    paid = Payment.objects.filter(paid_at__date=day)
    total = paid.aggregate(total=Sum("amount"))["total"] or 0
    log_action(
        "CREATE",
        name,
        day,
        {
            "paid": paid.count(),
            "amount": str(money(total)),
            "not_delivered": paid.filter(fulfilled_at=None).count(),
            "to_check": Payment.objects.filter(needs_check=True).count(),
        },
    )
    return True
