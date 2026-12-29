"""The figures of the panel. Everything is read from the database, nothing is made up."""

from datetime import date, timedelta
from decimal import Decimal

from django.apps import apps
from django.db.models import Case, Count, F, OuterRef, Q, QuerySet, Subquery, Sum, When
from django.template.defaultfilters import pluralize
from django.utils import timezone

from apps.accounts.models import User
from apps.administration import services as figures
from apps.administration.models import AuditLog
from apps.billing.models import Payment, Subscription
from apps.store.models import OrderItem, Product

from .models import PanelLayout, Task

Purpose = Payment.Purpose
LOW_STOCK = 5
# The colour belongs to the kind of sale, so a filter never changes it.
KIND_COLOURS = {
    Purpose.MEMBERSHIP: 1,
    Purpose.PT: 2,
    Purpose.STORE: 3,
    Purpose.CLASS_PACK: 4,
    Purpose.GIFT_CARD: 5,
    Purpose.TRANSFER: 6,
}


# Dates


def month_before(day: date) -> date:
    """The first day of the month before the month of day."""
    return (day.replace(day=1) - timedelta(days=1)).replace(day=1)


def quick_ranges(today: date) -> list[dict]:
    """The buttons above the sales report."""
    month, last_month = today.replace(day=1), month_before(today)
    ranges = (
        ("Today", today, today),
        ("7 days", today - timedelta(days=6), today),
        ("30 days", today - timedelta(days=29), today),
        ("This month", month, today),
        ("Last month", last_month, month - timedelta(days=1)),
        ("This year", today.replace(month=1, day=1), today),
    )
    return [{"label": label, "start": a, "end": b} for label, a, b in ranges]


def percent(part, whole) -> int:
    return round(part * 100 / whole) if whole else 0


# Sales


def total(payments: QuerySet) -> Decimal:
    return payments.aggregate(total=Sum("amount"))["total"] or Decimal(0)


def with_item(payments: QuerySet) -> QuerySet:
    """Adds item: the name of what was sold."""
    plan = Subscription.objects.filter(payment=OuterRef("pk")).order_by("pk")
    return payments.annotate(
        item=Case(
            When(
                purpose=Purpose.MEMBERSHIP, then=Subquery(plan.values("plan__name")[:1])
            ),
            When(purpose=Purpose.PT, then=F("pt_purchase__package__title")),
            When(purpose=Purpose.CLASS_PACK, then=F("class_pack__name")),
            When(purpose=Purpose.STORE, then=F("store_order__number")),
            default=None,
        )
    )


def sales_table(payments: QuerySet) -> QuerySet:
    """Rows of the list of sales, newest first."""
    return (
        with_item(payments)
        .select_related("member__user", "branch", "invoice")
        .order_by("-paid_at", "-pk")
    )


def sales_summary(payments: QuerySet, refunds: QuerySet) -> dict:
    sums = payments.aggregate(
        amount=Sum("amount"), gst=Sum("gst_amount"), count=Count("pk")
    )
    amount, back = sums["amount"] or Decimal(0), total(refunds)
    count = sums["count"]
    return {
        "amount": amount,
        "refunds": back,
        "net": amount - back,
        "gst": sums["gst"] or Decimal(0),
        "count": count,
        "average": amount / count if count else Decimal(0),
    }


def split_by(payments: QuerySet, field: str, names: dict | None = None) -> list[dict]:
    """Money per value of one field, largest first, with the share of the whole."""
    rows = list(
        payments.order_by()
        .values(key=F(field))
        .annotate(amount=Sum("amount"), count=Count("pk"))
        .order_by("-amount")
    )
    whole = sum(row["amount"] for row in rows)
    for row in rows:
        key = row["key"]
        row["label"] = (names or {}).get(key, key) or "Not set"
        row["percent"] = percent(row["amount"], whole)
    return rows


def split_by_kind(payments: QuerySet) -> list[dict]:
    rows = split_by(payments, "purpose", dict(Purpose.choices))
    for row in rows:
        row["colour"] = KIND_COLOURS.get(row["key"], 6)
    return rows


def sold_items(payments: QuerySet) -> list[dict]:
    """Every plan, pack, package and product that was sold: how many, and for how much."""
    kinds = dict(Purpose.choices)
    rows = [
        {
            "kind": kinds.get(row["purpose"], row["purpose"]),
            "name": row["item"] or kinds.get(row["purpose"], ""),
            "count": row["count"],
            "amount": row["amount"],
        }
        for row in with_item(payments.exclude(purpose=Purpose.STORE))
        .order_by()
        .values("purpose", "item")
        .annotate(count=Count("pk"), amount=Sum("amount"))
    ]
    products = (
        OrderItem.objects.filter(order__payment__in=payments.order_by().values("pk"))
        .order_by()
        .values(name=F("product__name"))
        .annotate(count=Sum("quantity"), amount=Sum(F("quantity") * F("price")))
    )
    rows += [{"kind": kinds[Purpose.STORE], **row} for row in products]
    return sorted(rows, key=lambda row: (-row["amount"], row["name"]))


# Cards of the overview


def numbers_card(user) -> dict:
    today = timezone.localdate()
    month, last_month = today.replace(day=1), month_before(today)
    last_day = month - timedelta(days=1)
    sales = figures.paid_payments(month, today)
    net = figures.net_revenue(month, today)
    before = figures.net_revenue(last_month, last_day)
    daily, daily_before = net / today.day, before / last_day.day
    kpis = figures.kpi_summary(with_money=False)
    conversion = _conversion(month, today)
    known = _members().count()
    return {
        "stats": [
            {
                "value": net,
                "is_money": True,
                "label": f"Sales this month, {sales.count()} sold",
                "icon": "briefcase_check",
                "colour": "primary",
                "percent": percent(net, before),
                "meaning": "of last month",
                "view": "admin:sales",
            },
            {
                "value": daily,
                "is_money": True,
                "label": "Daily average income",
                "icon": "account_balance_wallet",
                "colour": "secondary",
                "percent": percent(daily, daily_before),
                "meaning": "of last month",
                "view": "admin:sales",
            },
            {
                "value": f"{conversion}%",
                "label": f"Leads that joined, {kpis['new_leads']} new",
                "icon": "trending_up",
                "colour": "info",
                "percent": conversion,
                "meaning": "this month",
                "view": "admin:enquiries_enquiry_changelist",
            },
            {
                "value": kpis["active_members"],
                "label": "Active members",
                "icon": "group",
                "colour": "warning",
                "percent": percent(kpis["active_members"], known),
                "meaning": f"of {known} member{pluralize(known)}",
                "view": "admin:members_memberprofile_changelist",
            },
        ]
    }


def _members() -> QuerySet:
    from apps.members.models import MemberProfile

    members = MemberProfile.objects.filter(user__is_active=True)
    if figures.samples_left_out():
        members = members.exclude(user__email__iendswith=figures.SAMPLE_DOMAIN)
    return members


def _conversion(start: date, end: date) -> int:
    leads = figures.leads(start, end)
    return percent(leads.filter(status="CONVERTED").count(), leads.count())


def sold_card(user) -> dict:
    today = timezone.localdate()
    rows = split_by_kind(figures.paid_payments(today - timedelta(days=29), today))
    return {
        "rows": rows,
        "chart": {
            "type": "pie",
            "labels": [row["label"] for row in rows],
            "values": [float(row["amount"]) for row in rows],
            "colours": [row["colour"] for row in rows],
        },
    }


def months_card(user) -> dict:
    today = timezone.localdate()
    start = today.replace(day=1)
    for _ in range(11):
        start = month_before(start)
    rows = figures.revenue_by_period(start, today, period="month")
    week = today - timedelta(days=6)
    comparisons = [
        ("This month", rows[-1]["net"], rows[-2]["net"]),
        (
            "Last 7 days",
            figures.net_revenue(week, today),
            figures.net_revenue(week - timedelta(days=7), week - timedelta(days=1)),
        ),
        ("Last month", rows[-2]["net"], rows[-3]["net"]),
    ]
    return {
        "rows": rows,
        "has_sales": any(row["amount"] or row["refunds"] for row in rows),
        "chart": chart("bar", rows, "net"),
        "comparisons": [
            {
                "label": label,
                "value": now,
                "change": (now > then) - (now < then),
                "before": then,
            }
            for label, now, then in comparisons
        ],
    }


def days_card(user) -> dict:
    today = timezone.localdate()
    rows = figures.revenue_by_period(today - timedelta(days=29), today, period="day")
    return {
        "rows": rows,
        "net": sum(row["net"] for row in rows),
        "count": sum(row["count"] for row in rows),
        "chart": chart("area", rows, "net"),
    }


def chart(kind: str, rows: list[dict], key: str, *, money: bool = True) -> dict:
    """What static/custom_admin/charts.js needs to draw one chart."""
    return {
        "type": kind,
        "labels": [row["label"] for row in rows],
        "values": [float(row[key] or 0) for row in rows],
        "money": money,
    }


def trainers_card(user) -> dict:
    """The five trainers who earned most with coaching in the last 30 days."""
    from apps.training.models import PTSession

    today = timezone.localdate()
    start = today - timedelta(days=29)
    rows = [
        row
        for row in figures.payroll_rows(start, today)
        if row["sessions"] or row["classes"]
    ]
    rows.sort(key=lambda row: (-row["pt_value"], -row["classes"]))
    rows = rows[:5]
    first, last = figures.day_range(start, today)
    planned = dict(
        PTSession.objects.filter(
            trainer__in=[row["trainer"].pk for row in rows],
            starts_at__gte=first,
            starts_at__lt=last,
            status__in=["COMPLETED", "CANCELLED"],
        )
        .order_by()
        .values("trainer")
        .annotate(count=Count("pk"))
        .values_list("trainer", "count")
    )
    for row in rows:
        count = planned.get(row["trainer"].pk, 0)
        row["rate"] = percent(row["sessions"], count) if count else None
    return {"rows": rows}


def tasks_card(user) -> dict:
    tasks = list(Task.objects.filter(owner=user)[:30])
    return {
        "waiting": figures.dashboard_tasks(user),
        "tasks": tasks,
        "open": sum(not task.is_done for task in tasks),
    }


def latest_card(user) -> dict:
    today = timezone.localdate()
    payments = figures.paid_payments(today - timedelta(days=365), today)
    return {"rows": sales_table(payments)[:6]}


def changes_card(user) -> dict:
    entries = AuditLog.objects.select_related("actor").order_by("-created_at")[:7]
    names = {model.__name__: model._meta.verbose_name for model in apps.get_models()}
    return {
        "rows": [
            {
                "entry": entry,
                "what": names.get(entry.model_name, entry.model_name),
                "lines": figures.describe_changes(entry.changes)[:2],
            }
            for entry in entries
        ]
    }


def stock_card(user) -> dict:
    products = Product.objects.filter(is_active=True, stock__lte=LOW_STOCK)
    return {"rows": products.order_by("stock", "name")[:6], "limit": LOW_STOCK}


# key: (name, function, page behind "View details", report behind "Export")
CARDS = {
    "numbers": ("Key numbers", numbers_card, "admin:sales", None),
    "sold": ("What was sold", sold_card, "admin:sales", "sales"),
    "months": ("Sales by month", months_card, "admin:sales", "sales"),
    "days": ("Revenue", days_card, "admin:sales", "sales"),
    "trainers": ("Top trainers", trainers_card, "admin:report_payroll", "payroll"),
    "tasks": ("Tasks", tasks_card, "admin:custom_admin_task_changelist", None),
    "latest": ("Latest sales", latest_card, "admin:sales", "sales"),
    "changes": (
        "Latest changes",
        changes_card,
        "admin:administration_auditlog_changelist",
        None,
    ),
    "stock": ("Low stock", stock_card, "admin:store_product_changelist", None),
}


def hidden_cards(user) -> list[str]:
    layout = PanelLayout.objects.filter(user=user).first()
    return [key for key in layout.hidden if key in CARDS] if layout else []


def show_card(user, key: str, show: bool) -> None:
    layout, _ = PanelLayout.objects.get_or_create(user=user)
    hidden = {name for name in layout.hidden if name in CARDS}
    hidden = hidden - {key} if show else hidden | {key}
    layout.hidden = [name for name in CARDS if name in hidden]
    layout.save()


def overview_cards(user) -> list[dict]:
    """Only the cards that are shown are worked out."""
    hidden = hidden_cards(user)
    return [
        {
            "key": key,
            "name": name,
            "details": details,
            "export": export,
            "template": f"custom_admin/cards/{key}.html",
            **load(user),
        }
        for key, (name, load, details, export) in CARDS.items()
        if key not in hidden
    ]


# Sample accounts


def sample_sales() -> int:
    """How many sales are no real money: sample accounts of seed_demo, test payments."""
    sample = Q(member__user__email__iendswith=figures.SAMPLE_DOMAIN)
    test = Q(gateway__in=figures.TEST_GATEWAYS)
    return Payment.objects.filter(sample | test, paid_at__isnull=False).count()


def test_members() -> int:
    """How many members of "manage.py test_members" the figures count."""
    return User.objects.filter(email__iendswith=figures.TEST_DOMAIN).count()


# Numbers next to the menu


def menu_badges(user) -> dict[str, int]:
    from apps.billing.refunds import refund_tasks
    from apps.billing.services import payments_to_check
    from apps.core.services import visible_contact_messages

    return {
        "Sales": refund_tasks(user) + payments_to_check(user).count(),
        "Messages": visible_contact_messages(user).filter(is_resolved=False).count(),
    }
