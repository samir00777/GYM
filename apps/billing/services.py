import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.core import ratelimit
from apps.core.utils import format_inr, send_templated_email

from .gateways import (
    DummyGateway,
    GatewayError,
    PaymentGateway,
    ProviderPayment,
    RazorpayGateway,
)
from .models import (
    ClassPack,
    Coupon,
    CreditWallet,
    Invoice,
    MembershipPlan,
    MembershipTransfer,
    Payment,
    Referral,
    Subscription,
    add_months,
    money,
)

logger = logging.getLogger(__name__)

GATEWAYS = {gateway.name: gateway for gateway in (DummyGateway, RazorpayGateway)}
NOTIFY_CATEGORY = {"STORE": "STORE", "GIFT_CARD": "STORE", "PT": "TRAINING"}
RUNNING = (Subscription.Status.ACTIVE, Subscription.Status.FROZEN)

REFERRAL_FREE_DAYS = 7
REFERRAL_CREDITS = 2
RENEWAL_NOTICE_DAYS = 7
UNPAID_AFTER = timedelta(days=2)
PAY_PAGE_LIFETIME = timedelta(hours=24)


# Prices


@dataclass(frozen=True)
class Quote:
    """What something costs. Everything but total is before GST."""

    price: Decimal
    joining_fee: Decimal
    discount: Decimal
    taxable: Decimal
    gst: Decimal
    total: Decimal


def _quote(price, gst_percent, joining_fee=Decimal(0), discount=Decimal(0)) -> Quote:
    taxable = money(price - discount + joining_fee)
    gst = money(taxable * gst_percent / 100)
    return Quote(price, joining_fee, discount, taxable, gst, taxable + gst)


def quote_plan(
    plan: MembershipPlan, member=None, coupon: Coupon | None = None
) -> Quote:
    """Price of a plan. The joining fee is charged once, the coupon never covers it."""
    returning = member is not None and (
        member.subscriptions.filter(
            Q(status__in=[*RUNNING, Subscription.Status.EXPIRED])
            | Q(payment__status__in=Payment.MONEY_IN)
        ).exists()
    )
    return _quote(
        plan.price,
        plan.gst_percent,
        joining_fee=Decimal(0) if returning else plan.joining_fee,
        discount=plan.price - coupon.apply(plan.price) if coupon else Decimal(0),
    )


def quote_pack(pack: ClassPack) -> Quote:
    return _quote(pack.price, pack.gst_percent)


def try_coupon(code: str, plan: MembershipPlan | None, user) -> Coupon | None:
    """find_coupon() for a code somebody typed. Ten wrong codes in an hour are enough."""
    if (code or "").strip() and ratelimit.is_blocked("coupon", user.pk):
        raise ValidationError("Too many wrong codes. Try again in an hour.")
    try:
        return find_coupon(code, plan)
    except ValidationError:
        ratelimit.hit("coupon", user.pk, 10, 3600)
        raise


def find_coupon(code: str, plan: MembershipPlan | None, *, lock=False) -> Coupon | None:
    """The coupon for code, or None for an empty code. Raises when it cannot be used."""
    code = (code or "").strip().upper()
    if not code:
        return None
    coupons = Coupon.objects.select_for_update() if lock else Coupon.objects
    coupon = coupons.filter(code__iexact=code).first()
    if coupon is None:
        raise ValidationError("We do not know this coupon code. Check the spelling.")
    if not coupon.is_valid():
        raise ValidationError("This coupon has ended or has been used up.")
    if plan and not coupon.is_valid(plan):
        raise ValidationError(f"This coupon does not work for {plan.name}.")
    return coupon


# Payments


def get_gateway() -> PaymentGateway:
    """The provider named by settings.PAYMENT_GATEWAY."""
    return GATEWAYS[settings.PAYMENT_GATEWAY]()


def create_payment_order(
    member,
    purpose: str,
    amount,
    *,
    gst_amount=0,
    method: str = "UPI",
    branch=None,
    coupon: Coupon | None = None,
    class_pack: ClassPack | None = None,
) -> Payment:
    """Save a started payment and open its order with the gateway.

    amount includes gst_amount. Cash needs no order. A payment of 0 is paid at once;
    payment_page() then fulfils it.
    """
    gateway = get_gateway()
    is_cash = method == Payment.Method.CASH
    payment = Payment.objects.create(
        member=member,
        branch=branch or (member.branch if member else None),
        purpose=purpose,
        amount=money(amount),
        gst_amount=money(gst_amount),
        method=method,
        gateway="cash" if is_cash else gateway.name,
        coupon=coupon,
        class_pack=class_pack,
    )
    if not payment.amount:
        payment.mark_paid()
    elif not is_cash:
        _open_order(payment, gateway)
    return payment


def _open_order(payment: Payment, gateway: PaymentGateway) -> bool:
    try:
        payment.gateway_order_id = gateway.create_order(payment)
    except GatewayError:
        logger.exception("No gateway order for payment %s", payment.pk)
        return False
    payment.gateway = gateway.name
    payment.save(update_fields=["gateway", "gateway_order_id", "updated_at"])
    return True


def payment_page(request, payment: Payment):
    """The page where the person pays. A paid payment goes on to its receipt."""
    receipt = redirect("billing:success", pk=payment.pk)
    if payment.status in Payment.MONEY_IN:
        _deliver(payment)
        return receipt
    if payment.status == Payment.Status.REFUNDED:
        return receipt
    problem = _why_not_payable(payment)
    if problem:
        messages.error(request, problem)
        return redirect("billing:plans")

    gateway = get_gateway()
    if payment.gateway != gateway.name or not payment.gateway_order_id:
        _open_order(payment, gateway)
    return render(
        request,
        "billing/pay.html",
        {
            "payment": payment,
            "description": describe_payment(payment),
            "gateway": gateway,
            "checkout_data": gateway.checkout_data(payment),
            "at_desk": request.user.is_staff_role(),
        },
    )


def _why_not_payable(payment: Payment) -> str:
    if payment.method == Payment.Method.CASH:
        return "Cash is paid at the front desk."
    if payment.created_at < timezone.now() - PAY_PAGE_LIFETIME:
        return "This checkout is more than a day old. Please start again."
    if payment.coupon and not payment.coupon.is_valid():
        return (
            "The coupon has ended or has been used up. Please start the checkout again."
        )
    return ""


def settle_cash(payment: Payment) -> None:
    """Cash was taken at the desk: mark the payment paid and deliver what it is for."""
    with transaction.atomic():
        if payment.mark_paid():
            fulfil_payment(payment)


def confirm_payment(
    payment: Payment, data=None, *, paid: ProviderPayment | None = None
) -> bool:
    """Take a payment that has a proof, and deliver what it is for exactly once.

    The browser brings data with a signature. The webhook and the reconciliation bring
    paid, the provider's own report. Whoever comes first wins. False: nothing is proved,
    which does not mean that nothing was paid.
    """
    if paid is None:
        if payment.status not in (Payment.Status.CREATED, Payment.Status.FAILED):
            return True
        gateway = get_gateway()
        if payment.gateway != gateway.name or not gateway.verify(payment, data):
            return False
        provider_id = gateway.payment_id(data)
    else:
        provider_id = paid.id
        if paid.amount != payment.amount or paid.currency != "INR":
            flag_payment(
                payment,
                f"The provider reports {paid.amount} {paid.currency} for {paid.id}, "
                f"but {payment.amount} INR was due.",
            )
            return False
    if not payment.mark_paid(provider_id) and payment.gateway_payment_id:
        if paid and payment.gateway_payment_id != provider_id:
            flag_payment(payment, f"Paid a second time with {provider_id}.")
    _deliver(payment)
    return True


def _deliver(payment: Payment) -> None:
    """fulfil_payment() for paid money: a problem never hides that it was paid."""
    try:
        fulfil_payment(payment)
    except Exception as error:
        logger.exception("Payment %s is paid but not delivered", payment.pk)
        flag_payment(payment, f"Paid, but not delivered yet: {error}")


def flag_payment(payment: Payment, reason: str) -> None:
    """Put a payment on the list of payments that a person must look at."""
    from django.contrib.auth import get_user_model

    from apps.notifications.services import notify

    reason = " ".join(reason.split())[:300]
    changed = (
        Payment.objects.filter(pk=payment.pk)
        .exclude(needs_check=True, failure_reason=reason)
        .update(needs_check=True, failure_reason=reason)
    )
    payment.refresh_from_db()
    if not changed:
        return
    logger.error("Payment %s needs a check: %s", payment.pk, reason)
    branch = payment.branch_id or (payment.member and payment.member.branch_id)
    people = Q(role="ADMIN")
    if branch:
        people |= Q(role="BRANCH_MANAGER", home_branch=branch)
    for person in get_user_model().objects.filter(people, is_active=True):
        notify(
            person,
            f"Check payment {payment.pk}",
            reason,
            reverse("billing:payment_checks"),
            "MEMBERSHIP",
        )


def payments_to_check(user):
    """Payments that need a person: all for an admin, the branch's for a manager."""
    if user.role not in ("BRANCH_MANAGER", "ADMIN"):
        return Payment.objects.none()
    return payments_for(user).filter(needs_check=True)


def check_payment(payment: Payment) -> str:
    """Ask the provider about an open payment, and take it when it was paid.

    paid: done. pending: the bank still works on it. failed: every try was refused.
    open: nobody has tried. unknown: the provider did not answer, or a person must look.
    """
    payment.refresh_from_db()
    if payment.status not in (Payment.Status.CREATED, Payment.Status.FAILED):
        return "paid"
    gateway = get_gateway()
    if payment.gateway != gateway.name or not payment.gateway_order_id:
        return "open"
    try:
        tries = gateway.fetch_order_payments(payment.gateway_order_id)
    except GatewayError:
        logger.exception("No answer about payment %s", payment.pk)
        return "unknown"
    for paid in tries:
        if paid.status == "captured":
            return "paid" if confirm_payment(payment, paid=paid) else "unknown"
    if any(item.status in ("created", "authorized") for item in tries):
        return "pending"
    if not tries:
        return "open"
    fail_payment(payment, tries[0].error)
    return "failed"


def fail_payment(payment: Payment, reason: str = "") -> bool:
    """Nothing was paid. The member can still try again with the same order."""
    failed = Payment.objects.filter(
        pk=payment.pk, status=Payment.Status.CREATED
    ).update(status=Payment.Status.FAILED, failure_reason=reason[:300])
    payment.refresh_from_db()
    return bool(failed)


def payments_for(user):
    """Payments this user may see: their own, their branch's, or all for an admin."""
    payments = Payment.objects.select_related(
        "member__user", "branch", "class_pack", "coupon", "invoice"
    )
    if user.role == "MEMBER":
        return payments.filter(member=user.member_profile)
    if user.role == "ADMIN":
        return payments
    if not user.is_staff_role() or user.home_branch_id is None:
        return payments.none()
    return payments.filter(
        Q(branch=user.home_branch_id)
        | Q(branch=None, member__branch=user.home_branch_id)
    )


def desk_member(user, code: str):
    """The member a staff user may serve. Members of another branch give 404."""
    from apps.members.models import MemberProfile

    member = (
        MemberProfile.objects.select_related("user", "branch")
        .filter(member_code__iexact=(code or "").strip())
        .first()
    )
    if member is None:
        raise Http404("No member has this code.")
    allowed = user.role == "ADMIN" or (
        user.home_branch_id and member.branch_id in (None, user.home_branch_id)
    )
    if not allowed:
        raise Http404("This member belongs to another branch.")
    return member


def describe_payment(payment: Payment) -> str:
    """One line that says what the payment is for."""
    purpose = payment.purpose
    if purpose == Payment.Purpose.MEMBERSHIP:
        subscription = (
            payment.subscriptions.select_related("plan").order_by("pk").first()
        )
        if subscription:
            return (
                f"{subscription.plan.name}, {subscription.start_date:%d %b %Y} "
                f"to {subscription.end_date:%d %b %Y}"
            )
    elif purpose == Payment.Purpose.CLASS_PACK and payment.class_pack:
        pack = payment.class_pack
        return f"{pack.name}, {pack.credits} class credits"
    elif purpose == Payment.Purpose.PT and hasattr(payment, "pt_purchase"):
        purchase = payment.pt_purchase
        return f"{purchase.package.title} with {purchase.trainer}"
    elif purpose == Payment.Purpose.STORE and hasattr(payment, "store_order"):
        items = ", ".join(
            f"{item.product.name} x {item.quantity}"
            for item in payment.store_order.items.select_related("product")
        )
        return f"Order {payment.store_order.number}: {items}"
    elif purpose == Payment.Purpose.GIFT_CARD and hasattr(payment, "gift_card"):
        return f"Gift card of {format_inr(payment.gift_card.amount)}"
    elif purpose == Payment.Purpose.TRANSFER and hasattr(payment, "transfer"):
        return f"Membership transfer to {payment.transfer.to_email}"
    return payment.get_purpose_display()


def fulfil_payment(payment: Payment) -> None:
    """Deliver what a paid payment is for, write its invoice and tell the member.

    fulfilled_at is set in the same transaction, so a second call does nothing.
    """
    from apps.notifications.services import notify

    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.status not in Payment.MONEY_IN or payment.fulfilled_at:
            return
        _FULFIL[payment.purpose](payment)
        payment.fulfilled_at = timezone.now()
        payment.needs_check, payment.failure_reason = False, ""
        payment.save()
        invoice = _create_invoice(payment)
        if payment.coupon_id:
            Coupon.objects.filter(
                pk=payment.coupon_id, used_count__lt=F("max_uses")
            ).update(used_count=F("used_count") + 1)
        if payment.member:
            notify(
                payment.member.user,
                "Payment received",
                f"{format_inr(payment.amount)} for {describe_payment(payment)}. "
                f"Invoice {invoice.number}.",
                reverse("billing:success", args=[payment.pk]),
                NOTIFY_CATEGORY.get(payment.purpose, "MEMBERSHIP"),
            )
            transaction.on_commit(lambda: _email_invoice(invoice), robust=True)


def _fulfil_membership(payment: Payment) -> None:
    for subscription in payment.subscriptions.select_related("plan", "member__user"):
        activate_subscription(subscription)
        convert_enquiries(subscription.member)
        apply_referral_reward(subscription.member)


def _fulfil_class_pack(payment: Payment) -> None:
    pack = payment.class_pack
    wallet, _ = CreditWallet.objects.get_or_create(member=payment.member)
    wallet.add(pack.credits, pack.validity_days)


def _fulfil_pt(payment: Payment) -> None:
    from apps.training.services import activate_purchase

    activate_purchase(payment.pt_purchase)


def _fulfil_store(payment: Payment) -> None:
    from apps.store.services import complete_order

    complete_order(payment.store_order)


def _fulfil_gift_card(payment: Payment) -> None:
    from apps.store.services import activate_gift_card

    activate_gift_card(payment.gift_card)


def _fulfil_transfer(payment: Payment) -> None:
    complete_transfer(payment.transfer)


_FULFIL = {
    Payment.Purpose.MEMBERSHIP: _fulfil_membership,
    Payment.Purpose.CLASS_PACK: _fulfil_class_pack,
    Payment.Purpose.PT: _fulfil_pt,
    Payment.Purpose.STORE: _fulfil_store,
    Payment.Purpose.GIFT_CARD: _fulfil_gift_card,
    Payment.Purpose.TRANSFER: _fulfil_transfer,
}


# Invoices


def _create_invoice(payment: Payment) -> Invoice:
    """Next invoice of the series; tries again if two payments race for a number."""
    for attempt in range(5):
        try:
            with transaction.atomic():
                return Invoice.objects.create(
                    payment=payment,
                    taxable_amount=payment.amount - payment.gst_amount,
                    gst_amount=payment.gst_amount,
                )
        except IntegrityError:
            if attempt == 4 or Invoice.objects.filter(payment=payment).exists():
                raise


def gst_split(invoice: Invoice) -> tuple[Decimal, Decimal]:
    """CGST and SGST, one half each. An odd paisa goes to SGST."""
    central = money(invoice.gst_amount / 2)
    return central, invoice.gst_amount - central


def render_invoice_pdf(invoice: Invoice) -> bytes:
    """The GST invoice as a one-page A4 PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    from apps.core.models import SiteSetting

    def rupees(value):
        # The built-in PDF fonts have no rupee sign.
        return format_inr(value).replace("₹", "Rs. ")

    def text(*lines, style="Normal"):
        return Paragraph(
            "<br/>".join(escape(str(x)) for x in lines if x), styles[style]
        )

    site, styles = SiteSetting.load(), getSampleStyleSheet()
    payment, member = invoice.payment, invoice.payment.member
    seller = [site.gym_name]
    if payment.branch:
        seller += [payment.branch.name, payment.branch.address]
    if site.gst_number:
        seller.append(f"GSTIN: {site.gst_number}")
    buyer = ["Billed to"]
    if member:
        user = member.user
        buyer += [user, member.member_code, user.email, user.phone]
    else:
        buyer.append("Counter sale")

    rate = ""
    if payment.purpose != Payment.Purpose.STORE and invoice.taxable_amount:
        half = invoice.gst_amount * 50 / invoice.taxable_amount
        rate = f" ({half.quantize(Decimal('0.1')).normalize():f}%)"
    central, state = gst_split(invoice)
    description = Paragraph(
        escape(describe_payment(payment).replace("₹", "Rs. ")), styles["Normal"]
    )
    rows = [
        ["Description", "Amount"],
        [description, rupees(invoice.taxable_amount)],
        ["Taxable value", rupees(invoice.taxable_amount)],
        [f"CGST{rate}", rupees(central)],
        [f"SGST{rate}", rupees(state)],
        ["Total", rupees(payment.amount)],
    ]
    table = Table(rows, colWidths=[125 * mm, 45 * mm])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F5")),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#D9DEE5")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    parties = Table([[text(*seller), text(*buyer)]], colWidths=[85 * mm, 85 * mm])
    parties.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    paid_on = timezone.localtime(payment.paid_at or invoice.created_at)
    story = [
        text("Tax invoice", style="Title"),
        text(f"Invoice {invoice.number}", f"Date: {paid_on:%d %b %Y}"),
        Spacer(1, 6 * mm),
        parties,
        Spacer(1, 6 * mm),
        table,
        Spacer(1, 6 * mm),
        text(f"Paid by {payment.get_method_display()} on {paid_on:%d %b %Y}."),
    ]
    if payment.gateway == DummyGateway.name:
        story.append(text("Test payment. No money was taken."))
    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=f"Invoice {invoice.number}",
        author=site.gym_name,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
    ).build(story)
    return buffer.getvalue()


def invoice_filename(invoice: Invoice) -> str:
    return f"{invoice.number.replace('/', '-')}.pdf"


def invoice_pdf(invoice: Invoice) -> bytes:
    """The PDF of an invoice. The first one made is kept, so it never changes later."""
    if not invoice.pdf:
        invoice.pdf.save(
            invoice_filename(invoice), ContentFile(render_invoice_pdf(invoice))
        )
    with invoice.pdf.open("rb") as stored:
        return stored.read()


def _email_invoice(invoice: Invoice) -> None:
    payment = invoice.payment
    send_templated_email(
        f"Invoice {invoice.number}",
        "invoice",
        {
            "invoice": invoice,
            "payment": payment,
            "description": describe_payment(payment),
        },
        payment.member.user.email,
        attachments=[
            (invoice_filename(invoice), invoice_pdf(invoice), "application/pdf")
        ],
        user=payment.member.user,
    )


# Joining


def next_start_date(member, ignore: Subscription | None = None) -> date:
    """First day a new membership can start: today, or after the ones already paid."""
    running = member.subscriptions.filter(
        status__in=RUNNING, end_date__gte=timezone.localdate()
    )
    if ignore:
        running = running.exclude(pk=ignore.pk)
    last = running.order_by("-end_date").first()
    return last.end_date + timedelta(days=1) if last else timezone.localdate()


def start_membership(
    member,
    plan: MembershipPlan,
    branch,
    start_date: date,
    *,
    coupon_code: str = "",
    method: str = "UPI",
    replaces: Subscription | None = None,
) -> Payment:
    """Create a waiting membership and the payment that turns it on.

    replaces is an unpaid renewal that this checkout pays for instead.
    """
    with transaction.atomic():
        coupon = find_coupon(coupon_code, plan, lock=True)
        earliest = next_start_date(member)
        if start_date < earliest:
            raise ValidationError(
                f"The earliest start is {earliest:%d %b %Y}, when nothing else is running."
            )
        quote = quote_plan(plan, member, coupon)
        payment = create_payment_order(
            member,
            Payment.Purpose.MEMBERSHIP,
            quote.total,
            gst_amount=quote.gst,
            method=method,
            branch=branch,
            coupon=coupon,
        )
        if replaces:
            replaces.delete()
        Subscription.objects.create(
            member=member,
            plan=plan,
            branch=branch,
            payer=member.user,
            payment=payment,
            start_date=start_date,
            end_date=_end_date(start_date, plan),
        )
    return payment


def start_pack_purchase(member, pack: ClassPack, *, method: str = "UPI") -> Payment:
    quote = quote_pack(pack)
    return create_payment_order(
        member,
        Payment.Purpose.CLASS_PACK,
        quote.total,
        gst_amount=quote.gst,
        method=method,
        class_pack=pack,
    )


def _end_date(start: date, plan: MembershipPlan) -> date:
    return add_months(start, plan.duration_months) - timedelta(days=1)


def activate_subscription(subscription: Subscription) -> Subscription:
    """Turn a paid membership on. A late payment never costs the member days."""
    member, plan = subscription.member, subscription.plan
    start = max(
        subscription.start_date,
        timezone.localdate(),
        next_start_date(member, ignore=subscription),
    )
    subscription.start_date = start
    subscription.end_date = _end_date(start, plan)
    subscription.status = Subscription.Status.ACTIVE
    subscription.cancel_reason = ""
    subscription.save()
    # A prepared renewal nobody paid is out of date now: nobody should pay twice.
    member.subscriptions.filter(
        status=Subscription.Status.PENDING, payment=None
    ).exclude(pk=subscription.pk).delete()
    if member.branch_id is None:
        member.branch = subscription.branch
        member.save(update_fields=["branch", "updated_at"])
    _keep_covered_members(subscription)
    return subscription


def convert_enquiries(member) -> int:
    """Close the sales leads of someone who has joined, by email or phone number."""
    from apps.enquiries.models import Enquiry

    match = Q(email__iexact=member.user.email)
    digits = "".join(ch for ch in member.user.phone if ch.isdigit())[-10:]
    if len(digits) == 10:
        match |= Q(phone__endswith=digits)
    leads = Enquiry.objects.filter(match).exclude(status=Enquiry.Status.CONVERTED)
    for lead in leads:
        lead.convert()
    return len(leads)


def apply_referral_reward(member) -> bool:
    """Reward whoever referred this member, once, when the member has joined.

    A referrer with a membership gets free days; anyone else gets class credits.
    """
    from apps.notifications.services import notify

    referral = (
        Referral.objects.select_related("referrer__user")
        .filter(referred=member)
        .first()
    )
    if referral is None:
        return False
    if not Referral.objects.filter(pk=referral.pk, reward_given=False).update(
        reward_given=True
    ):
        return False
    referrer = referral.referrer
    last = (
        referrer.subscriptions.filter(
            status__in=RUNNING, end_date__gte=timezone.localdate()
        )
        .order_by("-end_date")
        .first()
    )
    if last:
        last.end_date += timedelta(days=REFERRAL_FREE_DAYS)
        last.save(update_fields=["end_date", "updated_at"])
        reward = f"{REFERRAL_FREE_DAYS} free days on your membership"
    else:
        wallet, _ = CreditWallet.objects.get_or_create(member=referrer)
        wallet.add(REFERRAL_CREDITS, validity_days=60)
        reward = f"{REFERRAL_CREDITS} class credits"
    notify(
        referrer.user,
        "Your referral joined",
        f"{member.user.first_name or 'Your friend'} joined with your code. "
        f"You get {reward}.",
        reverse("billing:subscription"),
        "MEMBERSHIP",
    )
    return True


# Access


def covers_branch(subscription: Subscription, branch) -> bool:
    """Whether the plan's access scope lets the member into this branch."""
    scope = subscription.plan.access_scope
    if scope == MembershipPlan.AccessScope.ALL:
        return True
    if scope == MembershipPlan.AccessScope.CITY:
        return subscription.branch.city.strip().lower() == branch.city.strip().lower()
    return subscription.branch_id == branch.pk


def membership_for(member, branch=None, day: date | None = None) -> Subscription:
    """The membership that lets this member into branch on day (default today).

    The one rule for check-in, classes and facilities. Raises ValidationError with the
    reason. Without a branch only the dates and freezes count.
    """
    day = day or timezone.localdate()
    current = list(
        member.subscriptions.filter(status__in=RUNNING, end_date__gte=day)
        .select_related("plan", "branch")
        .order_by("start_date")
    )
    running = [item for item in current if item.start_date <= day]
    usable = [item for item in running if not _frozen_on(item, day)]
    for subscription in usable:
        if branch is None or covers_branch(subscription, branch):
            return subscription
    if usable:
        place = usable[0].branch
        area = (
            f"branches in {place.city}"
            if usable[0].plan.access_scope == MembershipPlan.AccessScope.CITY
            else place.name
        )
        raise ValidationError(
            f"This membership covers {area} only, not {branch.name}.", code="scope"
        )
    if running:
        raise ValidationError(
            f"This membership is frozen until {running[0].frozen_until:%d %b %Y}. "
            "Resume it on the membership page first.",
            code="frozen",
        )
    if current:
        raise ValidationError(
            f"This membership starts on {current[0].start_date:%d %b %Y}.",
            code="not_started",
        )
    last = (
        member.subscriptions.exclude(status=Subscription.Status.PENDING)
        .order_by("-end_date")
        .first()
    )
    if last is None:
        raise ValidationError(
            "There is no membership on this account. Choose a plan first.", code="none"
        )
    if last.status == Subscription.Status.CANCELLED:
        raise ValidationError(
            "This membership was cancelled. Choose a plan to come back.",
            code="cancelled",
        )
    ended = "ended" if last.end_date < timezone.localdate() else "ends"
    raise ValidationError(
        f"This membership {ended} on {last.end_date:%d %b %Y}. Renew it first.",
        code="expired",
    )


def _frozen_on(subscription: Subscription, day: date) -> bool:
    return bool(
        subscription.frozen_from
        and subscription.frozen_until
        and subscription.frozen_from <= day < subscription.frozen_until
    )


# Couple, family and corporate plans


def is_owner(subscription: Subscription) -> bool:
    """Whether the member pays for it themselves. Covered people cannot change it."""
    return subscription.payer_id in (None, subscription.member.user_id)


def covered_subscriptions(subscription: Subscription):
    """The memberships of the other people on this plan."""
    return (
        Subscription.objects.filter(
            payer=subscription.payer,
            payment=subscription.payment,
            plan=subscription.plan,
            status__in=RUNNING,
        )
        .exclude(member=subscription.member)
        .exclude(payer=None)
        .select_related("member__user", "plan")
        .order_by("pk")
    )


def add_covered_member(subscription: Subscription, email: str) -> Subscription:
    """Put another member on a couple, family or corporate plan."""
    from apps.notifications.services import notify

    with transaction.atomic():
        subscription = Subscription.objects.select_for_update().get(pk=subscription.pk)
        plan = subscription.plan
        if not is_owner(subscription) or not subscription.is_active():
            raise ValidationError("Only the payer of a running plan can add people.")
        if covered_subscriptions(subscription).count() + 1 >= plan.max_members:
            raise ValidationError(
                f"This plan covers {plan.max_members} people and it is full."
            )
        member = _free_member(email, subscription.member)
        covered = _cover(subscription, member)
    notify(
        member.user,
        "You are on a shared membership",
        f"{subscription.member.user} added you to {plan.name}. "
        f"It runs until {covered.end_date:%d %b %Y}.",
        reverse("billing:subscription"),
        "MEMBERSHIP",
    )
    return covered


def _cover(subscription: Subscription, member) -> Subscription:
    return Subscription.objects.create(
        member=member,
        plan=subscription.plan,
        branch=subscription.branch,
        payer=subscription.payer,
        payment=subscription.payment,
        start_date=max(subscription.start_date, timezone.localdate()),
        end_date=subscription.end_date,
        status=Subscription.Status.ACTIVE,
        freeze_days_used=subscription.freeze_days_used,
    )


def remove_covered_member(subscription: Subscription, covered_id) -> None:
    """Take someone off the plan. Raises Subscription.DoesNotExist for a stranger."""
    from apps.notifications.services import notify

    covered = covered_subscriptions(subscription).get(pk=covered_id)
    covered.cancel("Removed by the payer")
    release_class_bookings(covered.member)
    notify(
        covered.member.user,
        "Your shared membership has ended",
        f"{subscription.member.user} took you off {subscription.plan.name}.",
        reverse("billing:plans"),
        "MEMBERSHIP",
    )


def _keep_covered_members(subscription: Subscription) -> None:
    """A renewed shared plan covers the same people as the one before."""
    if subscription.plan.max_members < 2:
        return
    previous = (
        Subscription.objects.filter(
            member=subscription.member,
            plan=subscription.plan,
            payer=subscription.payer,
            status__in=[*RUNNING, Subscription.Status.EXPIRED],
        )
        .exclude(pk=subscription.pk)
        .order_by("-end_date")
        .first()
    )
    if previous is None:
        return
    people = Subscription.objects.filter(
        payer=previous.payer,
        payment=previous.payment,
        plan=previous.plan,
        status=previous.status,
    ).exclude(member=previous.member)
    for old in people.select_related("member")[: subscription.plan.max_members - 1]:
        if next_start_date(old.member) <= subscription.start_date:
            _cover(subscription, old.member)


def _free_member(email: str, asking):
    """The member with this email, who must not have a membership of their own."""
    from apps.members.models import MemberProfile

    member = (
        MemberProfile.objects.select_related("user")
        .filter(user__email__iexact=(email or "").strip(), user__is_active=True)
        .first()
    )
    if member is None:
        raise ValidationError(
            "No member uses this email address. Ask them to sign up first."
        )
    if member == asking:
        raise ValidationError("This is your own email address. Enter someone else's.")
    if member.subscriptions.filter(
        status__in=RUNNING, end_date__gte=timezone.localdate()
    ).exists():
        raise ValidationError("This person already has a membership.")
    return member


# Freeze, cancel and transfer


def _own(subscription: Subscription) -> None:
    if not is_owner(subscription):
        raise ValidationError("Only the person who pays for this plan can change it.")


def _shift_later_memberships(subscription: Subscription, days: int) -> None:
    """Move the already paid memberships that follow this one."""
    move = timedelta(days=days)
    member_id, today = subscription.member_id, timezone.localdate()
    Subscription.objects.filter(
        member=member_id, status=Subscription.Status.ACTIVE, start_date__gt=today
    ).exclude(pk=subscription.pk).update(
        start_date=F("start_date") + move, end_date=F("end_date") + move
    )


def freeze_membership(subscription: Subscription, start: date, days: int) -> None:
    """Freeze a membership, and everyone on it, and free their class spots."""
    _own(subscription)
    try:
        with transaction.atomic():
            for item in [subscription, *covered_subscriptions(subscription)]:
                item.freeze(start, days)
                _shift_later_memberships(item, days)
                release_class_bookings(item.member, start, item.frozen_until)
    except ValueError as error:
        raise ValidationError(str(error)) from error


def resume_membership(subscription: Subscription) -> None:
    """End a freeze today and give the unused days back."""
    _own(subscription)
    with transaction.atomic():
        for item in [subscription, *covered_subscriptions(subscription)]:
            before = item.end_date
            item.unfreeze()
            _shift_later_memberships(item, (item.end_date - before).days)


def cancel_membership(subscription: Subscription, reason: str) -> None:
    """End a membership today for everyone on it."""
    from apps.notifications.services import notify

    _own(subscription)
    with transaction.atomic():
        for item in [subscription, *covered_subscriptions(subscription)]:
            item.cancel(reason)
            release_class_bookings(item.member)
            notify(
                item.member.user,
                "Membership cancelled",
                f"{item.plan.name} has ended. You can join again at any time.",
                reverse("billing:plans"),
                "MEMBERSHIP",
            )


def release_class_bookings(
    member, start: date | None = None, end: date | None = None
) -> None:
    """Cancel class bookings the membership no longer covers. Paid credits stay booked."""
    from apps.classes.models import ClassBooking
    from apps.classes.services import cancel_booking

    bookings = member.class_bookings.filter(
        status=ClassBooking.Status.BOOKED,
        used_credit=False,
        session__starts_at__gt=timezone.now(),
    ).select_related("session")
    if start:
        bookings = bookings.filter(session__starts_at__date__gte=start)
    if end:
        bookings = bookings.filter(session__starts_at__date__lt=end)
    for booking in bookings:
        try:
            membership_for(member, None, timezone.localdate(booking.session.starts_at))
        except ValidationError:
            cancel_booking(booking)


def transfer_quote(subscription: Subscription) -> Quote:
    fee = MembershipTransfer._meta.get_field("fee").get_default()
    return _quote(fee, subscription.plan.gst_percent)


def check_transfer(subscription: Subscription, to_email: str):
    """The member who can take this membership over. Raises when it is not possible."""
    _own(subscription)
    if (
        subscription.status != Subscription.Status.ACTIVE
        or not subscription.is_active()
    ):
        raise ValidationError(
            "Only a running membership that is not frozen can be transferred."
        )
    if covered_subscriptions(subscription).exists():
        raise ValidationError("Take the other people off your plan before you pass on.")
    return _free_member(to_email, subscription.member)


def request_transfer(subscription: Subscription, to_email: str) -> MembershipTransfer:
    """Save the request with the payment of its fee. Paying it moves the membership."""
    with transaction.atomic():
        target = check_transfer(subscription, to_email)
        subscription.transfers.filter(
            status=MembershipTransfer.Status.REQUESTED
        ).update(status=MembershipTransfer.Status.REJECTED)
        quote = transfer_quote(subscription)
        payment = create_payment_order(
            subscription.member,
            Payment.Purpose.TRANSFER,
            quote.total,
            gst_amount=quote.gst,
            branch=subscription.branch,
        )
        return MembershipTransfer.objects.create(
            subscription=subscription,
            to_email=target.user.email,
            fee=quote.price,
            payment=payment,
        )


def complete_transfer(transfer: MembershipTransfer) -> bool:
    """Move a paid transfer. If things changed meanwhile, tell staff to refund the fee."""
    from django.contrib.auth import get_user_model

    from apps.notifications.services import notify

    subscription = transfer.subscription
    old_member = transfer.payment.member
    try:
        if subscription.member != old_member:
            raise ValidationError("The membership has moved already.")
        new_member = check_transfer(subscription, transfer.to_email)
        moved = transfer.approve()
    except ValidationError:
        moved = False
    link = reverse("billing:subscription")
    if moved:
        subscription.payer = new_member.user
        subscription.auto_renew = False
        subscription.save(update_fields=["payer", "auto_renew", "updated_at"])
        release_class_bookings(old_member)
        until = f"until {subscription.end_date:%d %b %Y}"
        notify(
            old_member.user,
            "Membership transferred",
            f"{subscription.plan.name} now belongs to {new_member.user}.",
            link,
            "MEMBERSHIP",
        )
        notify(
            new_member.user,
            "You have a membership",
            f"{old_member.user} passed {subscription.plan.name} to you, {until}.",
            link,
            "MEMBERSHIP",
        )
        return True

    transfer.status = MembershipTransfer.Status.REJECTED
    transfer.save(update_fields=["status", "updated_at"])
    notify(
        old_member.user,
        "Transfer not possible",
        f"{transfer.to_email} can no longer take the membership. "
        "It stays yours. Ask the front desk to refund the fee.",
        link,
        "MEMBERSHIP",
    )
    managers = get_user_model().objects.filter(
        role="BRANCH_MANAGER", home_branch=subscription.branch, is_active=True
    )
    for manager in managers:
        notify(
            manager,
            "Refund a transfer fee",
            f"{old_member} paid {format_inr(transfer.payment.amount)} for a transfer "
            "that could not go through.",
            reverse("billing:success", args=[transfer.payment_id]),
            "MEMBERSHIP",
        )
    return False


# Daily work, run by the expire_subscriptions command


def resume_finished_freezes() -> int:
    finished = Subscription.objects.filter(
        status=Subscription.Status.FROZEN, frozen_until__lte=timezone.localdate()
    )
    for subscription in finished:
        subscription.unfreeze()
    return len(finished)


def expire_memberships() -> int:
    """Close the memberships whose last day has passed and tell the members."""
    from apps.notifications.services import notify

    today = timezone.localdate()
    ended = list(
        Subscription.objects.filter(status__in=RUNNING, end_date__lt=today)
        .select_related("member__user", "plan")
        .prefetch_related("member__subscriptions")
    )
    for subscription in ended:
        subscription.status = Subscription.Status.EXPIRED
        subscription.save(update_fields=["status", "updated_at"])
        continues = any(
            other.status in RUNNING and other.end_date >= today
            for other in subscription.member.subscriptions.all()
        )
        if not continues:
            notify(
                subscription.member.user,
                "Your membership has ended",
                f"{subscription.plan.name} ended on "
                f"{subscription.end_date:%d %b %Y}. Renew it to keep training.",
                reverse("billing:subscription"),
                "MEMBERSHIP",
            )
    return len(ended)


def close_unpaid_checkouts() -> int:
    """Cancel memberships that were never paid for, and renewals nobody took up."""
    waiting = Subscription.objects.filter(status=Subscription.Status.PENDING)
    return waiting.filter(
        Q(payment__isnull=False, created_at__lt=timezone.now() - UNPAID_AFTER)
        | Q(
            payment=None,
            start_date__lt=timezone.localdate() - timedelta(days=RENEWAL_NOTICE_DAYS),
        )
    ).update(status=Subscription.Status.CANCELLED, cancel_reason="Not paid")


def _ending_soon():
    """Running memberships in their last week with nothing paid to follow them."""
    today = timezone.localdate()
    ending = Subscription.objects.filter(
        status=Subscription.Status.ACTIVE,
        end_date__range=(today, today + timedelta(days=RENEWAL_NOTICE_DAYS)),
    ).select_related("member__user", "plan", "branch", "payer")
    return [item for item in ending if next_start_date(item.member, item) <= today]


def prepare_renewals() -> int:
    """Set up the renewal of members who asked for it. They still pay it themselves."""
    made = 0
    for subscription in _ending_soon():
        if not subscription.auto_renew or not is_owner(subscription):
            continue
        waiting = subscription.member.subscriptions.filter(
            status=Subscription.Status.PENDING, start_date__gt=subscription.end_date
        )
        if not waiting.exists() and subscription.plan.is_active:
            subscription.renew()
            made += 1
    return made


def schedule_ending_reminders() -> int:
    """Plan the reminder that a membership ends within a week, once per end date."""
    from apps.notifications.services import schedule_reminder

    ending = _ending_soon()
    for subscription in ending:
        last_day = subscription.end_date
        morning = timezone.make_aware(
            datetime.combine(last_day - timedelta(days=RENEWAL_NOTICE_DAYS), time(9))
        )
        schedule_reminder(
            subscription.member.user,
            "membership_ending",
            max(morning, timezone.now()),
            {
                "title": "Your membership ends soon",
                "message": f"{subscription.plan.name} ends on {last_day:%d %b %Y}. "
                "Renew it to keep your access.",
                "link": reverse("billing:subscription"),
            },
            dedupe_key=f"membership:{subscription.pk}:{last_day}",
        )
    return len(ending)
