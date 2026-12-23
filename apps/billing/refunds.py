"""Money back: who may ask and decide, what happens to the product, credit notes."""

import logging
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet, Sum
from django.urls import reverse
from django.utils import timezone

from apps.core.utils import format_inr

from .gateways import GatewayError
from .models import CreditNote, CreditWallet, Payment, Refund, Subscription, money
from .services import (
    GATEWAYS,
    RUNNING,
    flag_payment,
    payments_for,
    release_class_bookings,
)

logger = logging.getLogger(__name__)

HOW_LONG = {
    "ORIGINAL": "The money is back on your account in 5 to 7 working days.",
    "CASH": "You get the money at the front desk.",
    "WALLET": "We send you a gift card for the shop.",
}
SHOP_CREDIT_DAYS = 365
OPEN = (
    Refund.Status.REQUESTED,
    Refund.Status.APPROVED,
    Refund.Status.PROCESSING,
    Refund.Status.FAILED,
)


# How much


def refundable_amount(payment: Payment) -> Decimal:
    """What is left after all refunds that are done, on their way or asked for."""
    return max(payment.amount - _counted(payment), Decimal(0))


def _counted(payment: Payment) -> Decimal:
    counted = payment.refunds.filter(status__in=Refund.COUNTED)
    return counted.aggregate(total=Sum("amount"))["total"] or Decimal(0)


def suggested_refund(payment: Payment) -> tuple[Decimal, str]:
    """A fair amount: the part that was not used, and the words that explain it."""
    share, text = _unused(payment)
    amount = min(money(payment.amount * share), refundable_amount(payment))
    return amount, text


def _unused(payment: Payment) -> tuple[Decimal, str]:
    purpose, today = payment.purpose, timezone.localdate()
    if purpose == Payment.Purpose.MEMBERSHIP:
        membership = payment.subscriptions.order_by("pk").first()
        if membership is None or membership.status not in RUNNING:
            return Decimal(0), "This membership has ended."
        days = (membership.end_date - membership.start_date).days + 1
        left = (membership.end_date - max(today, membership.start_date)).days + 1
        left = max(0, min(left, days))
        return Decimal(left) / days, f"{left} of {days} days are not used."
    if purpose == Payment.Purpose.CLASS_PACK and payment.class_pack:
        credits, left = payment.class_pack.credits, _unused_credits(payment)
        return Decimal(left) / credits, f"{left} of {credits} credits are not used."
    if purpose == Payment.Purpose.PT and hasattr(payment, "pt_purchase"):
        purchase = payment.pt_purchase
        count = purchase.package.sessions_count
        left = purchase.sessions_left() if purchase.is_active() else 0
        return Decimal(left) / count, f"{left} of {count} sessions are not used."
    if purpose == Payment.Purpose.GIFT_CARD and _gift_card_was_used(payment):
        return Decimal(0), "The gift card was used already."
    return Decimal(1), "The full amount."


def _unused_credits(payment: Payment) -> int:
    wallet = CreditWallet.objects.filter(member=payment.member).first()
    return min(wallet.available(), payment.class_pack.credits) if wallet else 0


def _gift_card_was_used(payment: Payment) -> bool:
    card = getattr(payment, "gift_card", None)
    return card is not None and card.balance < card.amount


def why_no_refund(payment: Payment) -> str:
    """One sentence for a payment that cannot be refunded, or an empty text."""
    if payment.status == Payment.Status.DISPUTED:
        return "The bank works on a dispute about this payment. Wait for its answer."
    if payment.status in (Payment.Status.CREATED, Payment.Status.FAILED):
        return "Only money that arrived can go back."
    if not refundable_amount(payment):
        return "Everything is paid back already, or on its way."
    if _gift_card_was_used(payment):
        return "The gift card was used already, so it cannot be refunded."
    return ""


def default_method(payment: Payment) -> str:
    if payment.method == Payment.Method.CASH or not payment.gateway_payment_id:
        return Refund.Method.CASH
    return Refund.Method.ORIGINAL


# Who


def visible_refunds(user) -> QuerySet:
    return Refund.objects.filter(payment__in=payments_for(user)).select_related(
        "payment__member__user", "payment__branch", "requested_by", "decided_by"
    )


def why_not_decide(refund: Refund, user) -> str:
    """Why this person may not approve this refund, or an empty text."""
    if user.role not in ("BRANCH_MANAGER", "ADMIN"):
        return "A manager or an admin decides about refunds."
    member = refund.payment.member
    if user.pk == refund.requested_by_id or (member and member.user_id == user.pk):
        return "Somebody else must decide about your own request."
    if user.role == "BRANCH_MANAGER":
        # Several small refunds of one payment count together.
        counted = refund.payment.refunds.filter(
            Q(status__in=Refund.COUNTED) | Q(pk=refund.pk)
        )
        total = counted.aggregate(total=Sum("amount"))["total"]
        if total > settings.REFUND_MANAGER_LIMIT:
            limit = format_inr(settings.REFUND_MANAGER_LIMIT)
            return f"An admin decides about refunds above {limit}."
    return ""


def refund_tasks(user) -> int:
    """How many refunds wait for this person."""
    refunds = visible_refunds(user)
    cash = refunds.filter(status=Refund.Status.APPROVED, method=Refund.Method.CASH)
    if user.role not in ("BRANCH_MANAGER", "ADMIN"):
        return cash.count()
    waiting = refunds.filter(status__in=[Refund.Status.REQUESTED, Refund.Status.FAILED])
    return cash.count() + sum(not why_not_decide(item, user) for item in waiting)


# From the request to the money


def _locked(refund: Refund, *states) -> Refund:
    """The refund as it is now, when it is still in one of these states."""
    refund = Refund.objects.select_for_update().get(pk=refund.pk)
    if refund.status not in states:
        raise ValidationError(
            f"This refund has moved on: {refund.get_status_display().lower()}."
        )
    return refund


def request_refund(
    payment: Payment,
    amount,
    reason: str,
    by=None,
    *,
    note: str = "",
    method: str = "",
    end_product: bool = True,
    ends_on: date | None = None,
) -> Refund:
    """Ask for money back. by=None is the site itself, for example a failed transfer."""
    with transaction.atomic():
        # The lock keeps two requests at once from asking for more than was paid.
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        problem = why_no_refund(payment)
        if problem:
            raise ValidationError(problem)
        amount, most = money(amount), refundable_amount(payment)
        if not 0 < amount <= most:
            raise ValidationError(f"Enter an amount up to {format_inr(most)}.")
        refund = Refund.objects.create(
            payment=payment,
            amount=amount,
            reason=reason,
            note=note[:300],
            method=method or default_method(payment),
            end_product=end_product,
            ends_on=ends_on,
            requested_by=by,
        )
        _tell_member(refund, "Refund requested", "We look at it and write to you soon.")
        _tell_deciders(
            refund,
            f"Refund to decide: {format_inr(amount)}",
            f"{refund.get_reason_display()}. {note}".strip(),
        )
    return refund


def request_missing_refund(payment: Payment, reason: str, note: str, by=None):
    """The gym could not deliver: ask for all that is left, if there is anything."""
    if why_no_refund(payment):
        return None
    return request_refund(
        payment, refundable_amount(payment), reason, by, note=note, end_product=False
    )


def approve_refund(refund: Refund, by) -> Refund:
    """Say yes: what was bought ends now, and the money goes on its way."""
    problem = why_not_decide(refund, by)
    if problem:
        raise ValidationError(problem)
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
        refund = _locked(refund, Refund.Status.REQUESTED)
        # Things can change while a request waits: a dispute, or money sent back
        # in the provider's dashboard.
        if payment.status not in (Payment.Status.PAID, Payment.Status.PARTLY_REFUNDED):
            raise ValidationError(why_no_refund(payment))
        if _counted(payment) > payment.amount:
            raise ValidationError("Part of this money went back in the meantime.")
        refund.approve(by)
        if refund.end_product:
            reverse_fulfilment(refund.payment, refund.amount, refund.ends_on)
        _tell_member(refund, "Refund approved", HOW_LONG[refund.method])
    return send_refund(refund)


def send_refund(refund: Refund) -> Refund:
    """Hand an approved refund to the provider. Safe to repeat after an error."""
    if refund.method == Refund.Method.CASH:
        return refund  # The front desk pays it out and presses "Paid out".
    if refund.method == Refund.Method.WALLET:
        return complete_refund(refund)
    payment = refund.payment
    try:
        answer = GATEWAYS[payment.gateway]().refund(
            payment, refund.amount, refund.reference
        )
    except (GatewayError, KeyError) as error:
        logger.exception("Refund %s was not accepted", refund.pk)
        return fail_refund(refund, str(error) or type(error).__name__)
    Refund.objects.filter(pk=refund.pk).exclude(status=Refund.Status.DONE).update(
        status=Refund.Status.PROCESSING, gateway_refund_id=answer.id, error=""
    )
    refund.refresh_from_db()
    if answer.status == "processed":
        return complete_refund(refund)
    if answer.status == "failed":
        return fail_refund(refund, "The provider could not pay it back.")
    return refund


def try_again(refund: Refund, by, *, in_cash: bool = False) -> Refund:
    """A failed refund goes to the provider once more, or is paid out in cash."""
    problem = why_not_decide(refund, by)
    if problem:
        raise ValidationError(problem)
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
        refund = _locked(refund, Refund.Status.FAILED)
        if refund.amount > refundable_amount(payment):
            raise ValidationError("Another refund has taken this money already.")
        refund.status, refund.error = Refund.Status.APPROVED, ""
        if in_cash:
            refund.method = Refund.Method.CASH
        refund.save()
    return send_refund(refund)


def reject_refund(refund: Refund, by, note: str) -> Refund:
    """Say no, with a reason the member can read. A request can also be taken back."""
    if refund.requested_by_id != by.pk:
        problem = why_not_decide(refund, by)
        if problem:
            raise ValidationError(problem)
        if not note.strip():
            raise ValidationError("Write one sentence that explains the decision.")
    with transaction.atomic():
        refund = _locked(refund, Refund.Status.REQUESTED)
        refund.reject(by, note.strip())
        _tell_member(refund, "Refund not approved", refund.error)
    return refund


def complete_refund(refund: Refund) -> Refund:
    """The money is back: update the payment and write the credit note, once."""
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
        refund = Refund.objects.select_for_update().get(pk=refund.pk)
        if refund.status == Refund.Status.DONE:
            return refund
        if refund.status in (Refund.Status.REQUESTED, Refund.Status.REJECTED):
            raise ValidationError("This refund is not approved.")
        refund.complete()
        done = payment.refunds.filter(status=Refund.Status.DONE)
        payment.refunded_amount = done.aggregate(total=Sum("amount"))["total"]
        payment.status = (
            Payment.Status.REFUNDED
            if payment.refunded_amount >= payment.amount
            else Payment.Status.PARTLY_REFUNDED
        )
        payment.save(update_fields=["refunded_amount", "status", "updated_at"])
        refund.payment = payment
        if hasattr(payment, "invoice"):
            _create_credit_note(refund)
        if refund.method == Refund.Method.WALLET:
            _send_shop_credit(refund)
        _tell_member(refund, "Refund done", HOW_LONG[refund.method])
    return refund


def fail_refund(refund: Refund, error: str) -> Refund:
    """The provider said no. Staff can try again or pay in cash."""
    changed = (
        Refund.objects.filter(pk=refund.pk)
        .exclude(status__in=[Refund.Status.DONE, Refund.Status.FAILED])
        .update(status=Refund.Status.FAILED, error=error[:300])
    )
    refund.refresh_from_db()
    if changed:
        _tell_deciders(refund, f"Refund failed: {format_inr(refund.amount)}", error)
    return refund


def record_outside_refund(
    payment: Payment, amount, note: str, gateway_refund_id: str = ""
) -> Refund | None:
    """Money went back without this site, for example in the provider's dashboard."""
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        amount = min(money(amount), payment.amount - payment.refunded_amount)
        refund = None
        if amount > 0:
            refund = complete_refund(
                Refund.objects.create(
                    payment=payment,
                    amount=amount,
                    reason=Refund.Reason.OTHER,
                    note=note[:300],
                    status=Refund.Status.PROCESSING,
                    end_product=False,
                    gateway_refund_id=gateway_refund_id,
                )
            )
        payment.refresh_from_db()
        flag_payment(payment, f"{note} Decide what happens with the product.")
    return refund


def send_waiting_refunds() -> int:
    """Approved refunds that never reached the provider, because the site stopped."""
    waiting = Refund.objects.filter(
        status=Refund.Status.APPROVED,
        updated_at__lt=timezone.now() - timedelta(minutes=10),
    ).exclude(method=Refund.Method.CASH)
    return sum(
        send_refund(refund).status != Refund.Status.FAILED
        for refund in waiting.select_related("payment")
    )


def _create_credit_note(refund: Refund) -> CreditNote:
    payment, invoice = refund.payment, refund.payment.invoice
    if payment.refunded_amount >= payment.amount:
        # The last one takes the rest, so all credit notes add up to the invoice.
        written = invoice.credit_notes.aggregate(total=Sum("gst_amount"))["total"]
        gst = invoice.gst_amount - (written or 0)
    else:
        gst = money(invoice.gst_amount * refund.amount / payment.amount)
    for attempt in range(5):
        try:
            with transaction.atomic():
                return CreditNote.objects.create(
                    refund=refund,
                    invoice=invoice,
                    gst_amount=gst,
                    taxable_amount=refund.amount - gst,
                )
        except IntegrityError:
            if attempt == 4:
                raise


def _send_shop_credit(refund: Refund) -> None:
    from apps.store.models import GiftCard
    from apps.store.services import activate_gift_card

    member = refund.payment.member
    if member is None:
        raise ValidationError("Shop credit needs a member. Choose cash.")
    card = GiftCard.objects.create(
        amount=refund.amount,
        balance=refund.amount,
        recipient_email=member.user.email,
        expires_on=timezone.localdate() + timedelta(days=SHOP_CREDIT_DAYS),
    )
    activate_gift_card(card)


# What happens with the product


def reverse_fulfilment(payment: Payment, amount, ends_on: date | None = None) -> None:
    """Take back what is not used yet of the thing that was paid for."""
    _REVERSE.get(payment.purpose, _nothing)(payment, amount, ends_on)


def _nothing(payment, amount, ends_on) -> None:
    """A transfer that did not happen has nothing to take back."""


def _end_membership(payment, amount, ends_on) -> None:
    today = timezone.localdate()
    for membership in payment.subscriptions.filter(status__in=RUNNING):
        if ends_on and ends_on >= today and membership.start_date <= ends_on:
            if ends_on >= membership.end_date:
                continue
            Subscription.objects.filter(pk=membership.pk).update(
                end_date=ends_on, auto_renew=False, updated_at=timezone.now()
            )
        else:
            membership.cancel("Refunded")
        release_class_bookings(membership.member)


def _remove_credits(payment, amount, ends_on) -> None:
    if payment.class_pack:
        wallet = CreditWallet.objects.filter(member=payment.member).first()
        if wallet:
            wallet.spend(_unused_credits(payment))


def _close_training(payment, amount, ends_on) -> None:
    from apps.training.services import close_purchase

    if hasattr(payment, "pt_purchase"):
        close_purchase(payment.pt_purchase)


def _return_goods(payment, amount, ends_on) -> None:
    from apps.store.services import return_order

    if hasattr(payment, "store_order"):
        return_order(payment.store_order)


def _stop_gift_card(payment, amount, ends_on) -> None:
    if hasattr(payment, "gift_card"):
        card = type(payment.gift_card).objects.select_for_update()
        card = card.get(pk=payment.gift_card.pk)
        if card.balance < card.amount:
            raise ValidationError("The gift card was used in the meantime.")
        card.is_active, card.balance = False, 0
        card.save(update_fields=["is_active", "balance", "updated_at"])


_REVERSE = {
    Payment.Purpose.MEMBERSHIP: _end_membership,
    Payment.Purpose.CLASS_PACK: _remove_credits,
    Payment.Purpose.PT: _close_training,
    Payment.Purpose.STORE: _return_goods,
    Payment.Purpose.GIFT_CARD: _stop_gift_card,
}


# Messages


def _tell_member(refund: Refund, title: str, text: str) -> None:
    from apps.notifications.services import notify

    payment = refund.payment
    if payment.member:
        notify(
            payment.member.user,
            title,
            f"{format_inr(refund.amount)} for {payment.get_purpose_display().lower()}. "
            f"{text}",
            reverse("billing:success", args=[payment.pk]),
            "MEMBERSHIP",
        )


def _tell_deciders(refund: Refund, title: str, text: str) -> None:
    """Tell the managers of the branch, or the admins when it is above their limit."""
    from django.contrib.auth import get_user_model

    from apps.notifications.services import notify

    payment = refund.payment
    branch = payment.branch_id or (payment.member and payment.member.branch_id)
    staff = get_user_model().objects.filter(is_active=True)
    people = [
        person
        for person in staff.filter(role="BRANCH_MANAGER", home_branch=branch)
        if branch and not why_not_decide(refund, person)
    ]
    for person in people or staff.filter(role="ADMIN"):
        notify(person, title, text, reverse("billing:refunds"), "MEMBERSHIP")
