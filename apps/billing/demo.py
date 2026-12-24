"""Demo data: plans, class packs, coupons, memberships and their invoices."""

from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import (
    ClassPack,
    Coupon,
    CreditWallet,
    Invoice,
    MembershipPlan,
    Payment,
    Referral,
    Subscription,
    add_months,
)
from .services import REFERRAL_FREE_DAYS, quote_pack, quote_plan

# Before GST; with 18% every price comes out in whole rupees.
PLANS = {
    "classic-monthly": {
        "name": "Classic monthly",
        "tier": "CLASSIC",
        "duration_months": 1,
        "price": 2500,
        "joining_fee": 500,
        "features": ["Gym floor and lockers", "Workout and nutrition tools"],
    },
    "pro-quarterly": {
        "name": "Pro quarterly",
        "tier": "PRO",
        "duration_months": 3,
        "price": 6500,
        "joining_fee": 500,
        "access_scope": "CITY",
        "includes_classes": True,
        "freeze_days_allowed": 10,
        "is_popular": True,
        "features": ["Gym floor and lockers", "All group classes", "Sauna and steam"],
    },
    "student-half-year": {
        "name": "Student 6 months",
        "tier": "CLASSIC",
        "plan_type": "STUDENT",
        "duration_months": 6,
        "price": 10000,
        "includes_classes": True,
        "freeze_days_allowed": 21,
        "features": ["Gym floor and lockers", "All group classes", "For students"],
    },
    "pro-annual": {
        "name": "Pro annual",
        "tier": "PRO",
        "duration_months": 12,
        "price": 24000,
        "access_scope": "ALL",
        "includes_classes": True,
        "freeze_days_allowed": 30,
        "is_popular": True,
        "features": ["Gym floor and lockers", "All group classes", "Sauna and steam"],
    },
    "couple-annual": {
        "name": "Couple annual",
        "tier": "PRO",
        "plan_type": "COUPLE",
        "duration_months": 12,
        "price": 40000,
        "access_scope": "ALL",
        "max_members": 2,
        "includes_classes": True,
        "freeze_days_allowed": 45,
        "features": ["Two members, one payment", "All group classes for both"],
    },
    "elite-annual": {
        "name": "Elite annual",
        "tier": "ELITE",
        "duration_months": 12,
        "price": 50000,
        "access_scope": "ALL",
        "includes_classes": True,
        "freeze_days_allowed": 60,
        "features": [
            "Gym floor and lockers",
            "All group classes",
            "Sauna, steam and ice bath",
            "Members-only videos",
        ],
    },
}
PACKS = [
    ("4 classes", 4, 1600, 30),
    ("8 classes", 8, 2800, 60),
    ("20 classes", 20, 6000, 120),
]


def _moment(days_ago, hour=11):
    day = timezone.localdate() - timedelta(days=days_ago)
    return min(timezone.make_aware(datetime.combine(day, time(hour))), timezone.now())


def record_sale(
    member, purpose, amount, gst, days_ago, *, method="UPI", gateway="", **fields
):
    """A payment from the past with its invoice. Nobody is mailed about it."""
    paid_at = _moment(days_ago)
    is_cash = method == "CASH"
    payment = Payment.objects.create(
        member=member,
        branch=member.branch,
        purpose=purpose,
        amount=amount,
        gst_amount=gst,
        method=method,
        gateway=gateway or ("cash" if is_cash else "dummy"),
        status="PAID",
        paid_at=paid_at,
        fulfilled_at=paid_at,
        **fields,
    )
    if payment.gateway == "dummy":
        payment.gateway_order_id = f"dummy_demo_{payment.pk}"
        payment.save(update_fields=["gateway_order_id"])
    invoice = Invoice.objects.create(
        payment=payment, taxable_amount=amount - gst, gst_amount=gst
    )
    for row in (payment, invoice):
        type(row).objects.filter(pk=row.pk).update(created_at=paid_at)
    return payment


def sell_plan(member, plan, days_ago, method="UPI", coupon=None, gateway=""):
    start = timezone.localdate() - timedelta(days=days_ago)
    quote = quote_plan(plan, member, coupon)
    payment = record_sale(
        member,
        "MEMBERSHIP",
        quote.total,
        quote.gst,
        days_ago,
        method=method,
        gateway=gateway,
        coupon=coupon,
    )
    end = add_months(start, plan.duration_months) - timedelta(days=1)
    return Subscription.objects.create(
        member=member,
        plan=plan,
        branch=member.branch,
        payer=member.user,
        payment=payment,
        start_date=start,
        end_date=end,
        status="ACTIVE" if end >= timezone.localdate() else "EXPIRED",
    )


def monthly_until(last_day, months):
    """Start of each of so many monthly plans, in days ago, the last ending then."""
    first = last_day + timedelta(days=1)
    today = timezone.localdate()
    return [(today - add_months(first, -back)).days for back in range(months, 0, -1)]


def _add_memberships(members, plans, coupon):
    today = timezone.localdate()
    sales = [
        (200, 0, "pro-quarterly", "UPI", None),
        (107, 0, "pro-annual", "CARD", None),
        (175, 1, "couple-annual", "EMI", None),
        (118, 4, "pro-annual", "NET_BANKING", coupon),
        (100, 5, "student-half-year", "UPI", None),
        (60, 7, "elite-annual", "CARD", None),
    ]
    # One member is about to run out and one has not renewed.
    for number, last_day, months in ((2, 5, 5), (6, -9, 2)):
        for back in monthly_until(today + timedelta(days=last_day), months):
            sales.append((back, number, "classic-monthly", "CASH", None))
    for days_ago, number, slug, method, used in sorted(sales, key=lambda row: -row[0]):
        sell_plan(members[number], plans[slug], days_ago, method, used)
    if coupon:
        Coupon.objects.filter(pk=coupon.pk).update(used_count=1)

    shared = members[1].subscriptions.get()
    Subscription.objects.create(
        member=members[3],
        plan=shared.plan,
        branch=members[3].branch,
        payer=shared.payer,
        payment=shared.payment,
        start_date=today - timedelta(days=138),
        end_date=shared.end_date,
        status="ACTIVE",
    )
    members[5].subscriptions.get().freeze(today - timedelta(days=2), 10)

    ending = members[2].subscriptions.get(status="ACTIVE")
    ending.auto_renew = True
    ending.save()
    ending.renew()


def _add_referral(referrer, friend):
    _, created = Referral.objects.get_or_create(
        referred=friend, defaults={"referrer": referrer, "reward_given": True}
    )
    if created:
        subscription = referrer.active_subscription()
        subscription.end_date += timedelta(days=REFERRAL_FREE_DAYS)
        subscription.save()


def _add_credits(member, pack):
    quote = quote_pack(pack)
    record_sale(member, "CLASS_PACK", quote.total, quote.gst, 20, class_pack=pack)
    CreditWallet.objects.create(
        member=member,
        balance=pack.credits,
        expires_on=timezone.localdate() + timedelta(days=pack.validity_days - 20),
    )


def load(ctx):
    today = timezone.localdate()
    plans = {
        slug: MembershipPlan.objects.get_or_create(slug=slug, defaults=fields)[0]
        for slug, fields in PLANS.items()
    }
    packs = [
        ClassPack.objects.get_or_create(
            name=name,
            defaults={"credits": credits, "price": price, "validity_days": days},
        )[0]
        for name, credits, price, days in PACKS
    ]
    welcome, _ = Coupon.objects.get_or_create(
        code="WELCOME10",
        defaults={
            "discount_type": "PERCENT",
            "value": 10,
            "valid_from": today - timedelta(days=150),
            "valid_to": today + timedelta(days=90),
        },
    )
    yearly, created = Coupon.objects.get_or_create(
        code="YEAR2000",
        defaults={
            "discount_type": "FLAT",
            "value": 2000,
            "valid_from": today - timedelta(days=10),
            "valid_to": today + timedelta(days=30),
            "max_uses": 50,
        },
    )
    if created:
        yearly.plans.set([plans["pro-annual"], plans["elite-annual"]])

    if not Subscription.objects.filter(member__in=ctx.members).exists():
        # Plans made just now come with typed-in numbers; read them back as decimals.
        fresh = {plan.slug: plan for plan in MembershipPlan.objects.all()}
        _add_memberships(ctx.members, fresh, Coupon.objects.get(pk=welcome.pk))
        _add_referral(ctx.members[0], ctx.members[2])
        _add_credits(ctx.members[2], ClassPack.objects.get(pk=packs[1].pk))
