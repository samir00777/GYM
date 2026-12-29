import csv
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import (
    Avg,
    Count,
    DateTimeField,
    F,
    Max,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
)
from django.db.models.functions import (
    ExtractHour,
    TruncDate,
    TruncMonth,
    TruncWeek,
)
from django.http import StreamingHttpResponse
from django.utils import timezone

from .middleware import current_actor
from .models import (
    Announcement,
    AuditLog,
    CommissionRule,
    EquipmentAsset,
    MaintenanceTicket,
    StaffShift,
)

RISK_DAYS = 14
PAISE = Decimal("0.01")
# Spreadsheet programs run a cell that starts with one of these as a formula.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")

# None means every branch, a list of ids means only those branches.
Scope = list[int] | None


def log_action(
    action: str, model_name: str, object_id="", changes: dict | None = None
) -> AuditLog:
    """Write one audit entry. The actor and IP address come from the middleware."""
    user, ip_address = current_actor.get()
    if user is not None and not user.is_authenticated:
        user = None
    return AuditLog.objects.create(
        actor_id=user.pk if user else None,
        action=action,
        model_name=model_name,
        object_id=str(object_id),
        changes=changes or {},
        ip_address=ip_address,
    )


def describe_changes(changes: dict) -> list[str]:
    """Lines for people: "price: 1000.00 → 1200.00"."""
    lines = []
    for name, value in changes.items():
        label = name.replace("_", " ")
        if isinstance(value, list) and len(value) == 2:
            old, new = ("empty" if item is None else item for item in value)
            text = new if value[0] is None else f"{old} → {new}"
        else:
            text = value
        lines.append(f"{label}: {text}")
    return lines


# Who sees which branch


def branch_scope(user, branch=None) -> Scope:
    """Branch ids this person's figures may cover; None is every branch.

    An admin may narrow the figures to one branch. Other staff always get their own.
    """
    if user.role == "ADMIN":
        return [branch.pk] if branch else None
    return [user.home_branch_id] if user.home_branch_id else []


# seed_demo gives its people addresses at example.com. That name is reserved for
# examples, so no real person can have one.
SAMPLE_DOMAIN = "@example.com"
# The members of "manage.py test_members". The panel counts them and says so. No real
# address ends in .test either.
TEST_DOMAIN = "@gainzfit.test"
_samples_left_out: ContextVar[bool] = ContextVar("samples_left_out", default=False)
# Where the figures of this module find the email address of the person.
EMAIL_OF = {
    "CheckIn": ("member__user__email", "trial_pass__enquiry__email"),
    "Enquiry": ("email",),
    "Payment": ("member__user__email",),
    "Refund": ("payment__member__user__email",),
    "StaffShift": ("staff__email",),
    "Subscription": ("member__user__email",),
    "TrainerProfile": ("user__email",),
}
# The test payment services take no money, whoever used them.
TEST_GATEWAYS = settings.TEST_GATEWAYS
GATEWAY_OF = {"Payment": "gateway", "Refund": "payment__gateway"}


@contextmanager
def without_samples(active: bool = True) -> Iterator[None]:
    """Inside this block the figures leave out sample accounts and test payments."""
    token = _samples_left_out.set(active)
    try:
        yield
    finally:
        _samples_left_out.reset(token)


def samples_left_out() -> bool:
    return _samples_left_out.get()


def _within(queryset: QuerySet, scope: Scope, field: str = "branch") -> QuerySet:
    """Every figure of this module goes through here: branches, and sample accounts."""
    if _samples_left_out.get():
        table = queryset.model.__name__
        for email in EMAIL_OF.get(table, ()):
            queryset = queryset.exclude(**{f"{email}__iendswith": SAMPLE_DOMAIN})
        if table in GATEWAY_OF:
            queryset = queryset.exclude(
                **{f"{GATEWAY_OF[table]}__in": TEST_GATEWAYS}
            )
    return queryset if scope is None else queryset.filter(**{f"{field}__in": scope})


def dashboard_tasks(user) -> list[dict]:
    """What waits for this person: text, address and the words of the link."""
    from django.urls import reverse

    from apps.billing.refunds import refund_tasks
    from apps.billing.services import payments_to_check
    from apps.core.models import SiteSetting
    from apps.core.services import visible_contact_messages
    from apps.notifications.services import failed_deliveries

    tasks = []
    waiting = list(visible_contact_messages(user).filter(is_resolved=False))
    if waiting:
        late = sum(message.is_late for message in waiting)
        text = _count(len(waiting), "contact message") + " to answer"
        tasks.append(
            {
                "text": (
                    f"{text}, {late} for more than 8 working hours" if late else text
                ),
                "is_late": bool(late),
                "url": reverse("core:contact_inbox"),
                "action": "Open the messages",
            }
        )
    if user.role == "ADMIN" and not SiteSetting.load().gst_rate_confirmed:
        tasks.append(
            {
                "text": "GST rate not confirmed by an accountant",
                "is_late": False,
                "url": reverse("admin:core_sitesetting_change", args=[1]),
                "action": "Open the settings",
            }
        )
    refunds = refund_tasks(user)
    if refunds:
        tasks.append(
            {
                "text": _count(refunds, "refund waits", "refunds wait") + " for you",
                "is_late": False,
                "url": reverse("billing:refunds"),
                "action": "Open the refunds",
            }
        )
    checks = payments_to_check(user).count()
    if checks:
        tasks.append(
            {
                "text": _count(checks, "payment needs", "payments need") + " a check",
                "is_late": True,
                "url": reverse("billing:payment_checks"),
                "action": "Look at them",
            }
        )
    failed = failed_deliveries(user).count()
    if failed:
        tasks.append(
            {
                "text": _count(failed, "email or text", "emails or texts")
                + " could not be sent",
                "is_late": True,
                "url": reverse("notifications:deliveries"),
                "action": "See why",
            }
        )
    return tasks


def _count(number: int, one: str, many: str = "") -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def day_range(start: date, end: date) -> tuple[datetime, datetime]:
    """Aware datetimes from the start of the first day to the end of the last."""
    return (
        timezone.make_aware(datetime.combine(start, time.min)),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)),
    )


def _between(queryset: QuerySet, field: str, start: date, end: date) -> QuerySet:
    first, last = day_range(start, end)
    return queryset.filter(**{f"{field}__gte": first, f"{field}__lt": last})


# Dashboard


def _running_subscriptions(scope: Scope) -> QuerySet:
    from apps.billing.models import Subscription

    today = timezone.localdate()
    return _within(
        Subscription.objects.filter(
            status__in=["ACTIVE", "FROZEN"], start_date__lte=today, end_date__gte=today
        ),
        scope,
    )


def paid_payments(start: date, end: date, scope: Scope = None) -> QuerySet:
    from apps.billing.models import Payment

    return _within(
        _between(
            # A payment that was only marked as refunded by hand never counted as income.
            Payment.objects.filter(
                Q(status__in=Payment.MONEY_IN) | Q(refunded_amount__gt=0)
            ),
            "paid_at",
            start,
            end,
        ),
        scope,
    )


def refunds_done(start: date, end: date, scope: Scope = None) -> QuerySet:
    """Money that went back in this time, also for older payments."""
    from apps.billing.models import Refund

    done = _between(Refund.objects.filter(status="DONE"), "done_at", start, end)
    return _within(done, scope, "payment__branch")


def net_revenue(start: date, end: date, scope: Scope = None) -> Decimal:
    return _total(paid_payments(start, end, scope)) - _total(
        refunds_done(start, end, scope)
    )


def visits(start: date, end: date, scope: Scope = None) -> QuerySet:
    from apps.attendance.models import CheckIn

    return _within(_between(CheckIn.objects.all(), "checked_in_at", start, end), scope)


def leads(start: date, end: date, scope: Scope = None) -> QuerySet:
    from apps.enquiries.models import Enquiry

    return _within(_between(Enquiry.objects.all(), "created_at", start, end), scope)


def kpi_summary(scope: Scope = None, *, with_money: bool = True) -> dict:
    """The figures at the top of the staff dashboard."""
    today = timezone.localdate()
    month_start = today.replace(day=1)
    summary = {
        "active_members": _running_subscriptions(scope)
        .values("member")
        .distinct()
        .count(),
        "new_leads": leads(month_start, today, scope).count(),
        "conversion_rate": _conversion_rate(month_start, today, scope),
        "checkins_today": visits(today, today, scope).count(),
        "at_risk": churn_risk_members(scope).count(),
        "open_tickets": _within(
            MaintenanceTicket.objects.exclude(status="RESOLVED"), scope, "asset__branch"
        ).count(),
    }
    if with_money:
        summary["revenue_today"] = net_revenue(today, today, scope)
        summary["revenue_month"] = net_revenue(month_start, today, scope)
    return summary


def _total(payments: QuerySet) -> Decimal:
    return payments.aggregate(total=Sum("amount"))["total"] or Decimal(0)


def _conversion_rate(start: date, end: date, scope: Scope) -> int:
    from apps.core.models import Branch
    from apps.enquiries.services import conversion_rate

    if scope is None:
        return conversion_rate(start, end)
    branch = Branch.objects.filter(pk__in=scope).first()
    return conversion_rate(start, end, branch) if branch else 0


def churn_risk_members(scope: Scope = None) -> QuerySet:
    """Members with no visit for 14 days, or a plan that ends within 14 days.

    Adds last_visit and ends_on to each member. Frozen members are away on purpose,
    and a renewal that is already paid for moves ends_on.
    """
    from apps.attendance.models import CheckIn
    from apps.billing.models import Subscription
    from apps.members.models import MemberProfile

    today = timezone.localdate()
    limit = today - timedelta(days=RISK_DAYS)
    running = (
        _running_subscriptions(scope)
        .filter(status="ACTIVE")
        .values("member")
        .annotate(since=Max("start_date"))
    )
    last_visit = (
        CheckIn.objects.filter(member=OuterRef("pk"))
        .order_by("-checked_in_at")
        .values("checked_in_at")[:1]
    )
    ends_on = (
        Subscription.objects.filter(member=OuterRef("pk"), status="ACTIVE")
        .order_by("-end_date")
        .values("end_date")[:1]
    )
    first_start = (
        Subscription.objects.filter(
            member=OuterRef("pk"), status__in=["ACTIVE", "FROZEN", "EXPIRED"]
        )
        .order_by("start_date")
        .values("start_date")[:1]
    )
    visit_limit = day_range(limit, limit)[1]
    return (
        MemberProfile.objects.filter(
            pk__in=running.values("member"), user__is_active=True
        )
        .annotate(
            last_visit=Subquery(last_visit, output_field=DateTimeField()),
            ends_on=Subquery(ends_on),
            member_since=Subquery(first_start),
        )
        .filter(
            Q(last_visit__lt=visit_limit)
            | Q(last_visit__isnull=True, member_since__lte=limit)
            | Q(ends_on__lte=today + timedelta(days=RISK_DAYS))
        )
        .select_related("user", "branch")
        .order_by("ends_on", "pk")
    )


def risk_row(member) -> dict:
    """Why this member is on the list, and a WhatsApp message ready to send."""
    from apps.core.models import SiteSetting
    from apps.core.utils import whatsapp_link

    today = timezone.localdate()
    reasons = []
    last_day = timezone.localdate(member.last_visit) if member.last_visit else None
    away = (today - last_day).days if last_day else None
    if last_day is None and member.member_since <= today - timedelta(days=RISK_DAYS):
        reasons.append("No visit yet")
    elif away is not None and away >= RISK_DAYS:
        reasons.append(f"Last visit {away} days ago")
    days_left = (member.ends_on - today).days
    ending = days_left <= RISK_DAYS
    if ending:
        reasons.append(
            "Plan ends today"
            if days_left == 0
            else f"Plan ends in {days_left} day{'' if days_left == 1 else 's'}"
        )
    gym = SiteSetting.load().gym_name
    name = member.user.first_name or "there"
    if ending:
        text = (
            f"Hi {name}, this is {gym}. Your membership ends on "
            f"{member.ends_on:%d %b %Y}. Shall we renew it for you?"
        )
    else:
        text = (
            f"Hi {name}, this is {gym}. We have not seen you for a while. "
            "Can we help you plan your next workout?"
        )
    return {
        "member": member,
        "reasons": reasons,
        "whatsapp": whatsapp_link(member.user.phone, text) if member.user.phone else "",
    }


# Reports


def pick_period(start: date, end: date) -> str:
    """Days for up to 5 weeks, weeks for up to 6 months, months above that."""
    length = (end - start).days + 1
    if length <= 35:
        return "day"
    return "week" if length <= 183 else "month"


def _period_starts(start: date, end: date, period: str) -> list[date]:
    if period == "day":
        return [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if period == "week":
        first = start - timedelta(days=start.weekday())
        return [first + timedelta(weeks=i) for i in range((end - first).days // 7 + 1)]
    months, current = [], start.replace(day=1)
    while current <= end:
        months.append(current)
        current = (current + timedelta(days=32)).replace(day=1)
    return months


def _truncate(period: str, field: str):
    functions = {"day": TruncDate, "week": TruncWeek, "month": TruncMonth}
    return functions[period](field)


def _as_day(value) -> date:
    return timezone.localdate(value) if isinstance(value, datetime) else value


def period_label(day: date, period: str) -> str:
    return {
        "day": f"{day.day} {day:%b}",
        "week": f"Week of {day.day} {day:%b}",
        "month": f"{day:%b %Y}",
    }[period]


def revenue_by_period(
    start: date, end: date, scope: Scope = None, period: str | None = None
) -> list[dict]:
    """Money per day, week or month, with zero rows for quiet periods."""
    return money_by_period(
        paid_payments(start, end, scope),
        refunds_done(start, end, scope),
        start,
        end,
        period,
    )


def money_by_period(
    payments: QuerySet,
    refunds: QuerySet,
    start: date,
    end: date,
    period: str | None = None,
) -> list[dict]:
    """The same for payments and refunds that are already chosen.

    amount is all that was paid, refunds what went back, and net the rest.
    """
    period = period or pick_period(start, end)
    rows = (
        payments.annotate(bucket=_truncate(period, "paid_at"))
        .values("bucket")
        .annotate(amount=Sum("amount"), gst=Sum("gst_amount"), count=Count("id"))
        .order_by("bucket")
    )
    found = {_as_day(row["bucket"]): row for row in rows}
    back = {
        _as_day(row["bucket"]): row["amount"]
        for row in refunds.annotate(bucket=_truncate(period, "done_at"))
        .values("bucket")
        .annotate(amount=Sum("amount"))
        .order_by("bucket")
    }
    empty = {"amount": Decimal(0), "gst": Decimal(0), "count": 0}
    result = []
    for day in _period_starts(start, end, period):
        row, returned = found.get(day, empty), back.get(day, Decimal(0))
        result.append(
            {
                "day": day,
                "label": period_label(day, period),
                "amount": row["amount"],
                "refunds": returned,
                "net": row["amount"] - returned,
                "gst": row["gst"],
                "count": row["count"],
            }
        )
    return result


def revenue_by_purpose(start: date, end: date, scope: Scope = None) -> list[dict]:
    """Paid money per kind of sale, largest first."""
    from apps.billing.models import Payment

    names = dict(Payment.Purpose.choices)
    rows = (
        paid_payments(start, end, scope)
        .values("purpose")
        .annotate(amount=Sum("amount"), count=Count("id"))
        .order_by("-amount")
    )
    return [
        {
            "label": names.get(row["purpose"], row["purpose"]),
            "amount": row["amount"],
            "count": row["count"],
        }
        for row in rows
    ]


def visits_by_period(
    start: date, end: date, scope: Scope = None, period: str | None = None
) -> list[dict]:
    """Check-ins and different members per day, week or month."""
    period = period or pick_period(start, end)
    rows = (
        visits(start, end, scope)
        .annotate(bucket=_truncate(period, "checked_in_at"))
        .values("bucket")
        .annotate(count=Count("id"), members=Count("member", distinct=True))
        .order_by("bucket")
    )
    found = {_as_day(row["bucket"]): row for row in rows}
    return [
        {
            "day": day,
            "label": period_label(day, period),
            "count": found[day]["count"] if day in found else 0,
            "members": found[day]["members"] if day in found else 0,
        }
        for day in _period_starts(start, end, period)
    ]


def attendance_summary(start: date, end: date, scope: Scope = None) -> dict:
    queryset = visits(start, end, scope)
    totals = queryset.aggregate(
        visits=Count("id"),
        members=Count("member", distinct=True),
    )
    busiest = (
        queryset.annotate(hour=ExtractHour("checked_in_at"))
        .values("hour")
        .annotate(count=Count("id"))
        .order_by("-count", "hour")
        .first()
    )
    length = (
        queryset.filter(checked_out_at__isnull=False)
        .annotate(length=F("checked_out_at") - F("checked_in_at"))
        .aggregate(average=Avg("length"))["average"]
    )
    return {
        **totals,
        "per_day": round(totals["visits"] / ((end - start).days + 1), 1),
        "busiest_hour": f"{busiest['hour']:02d}:00" if busiest else None,
        "average_minutes": round(length.total_seconds() / 60) if length else None,
    }


def retention_by_month(months: int = 6, scope: Scope = None) -> list[dict]:
    """Per month: members active on day one, and how many still were at its end.

    The current month counts up to today. A cancelled membership ends on the day it
    was cancelled, taken from the last change to the row.
    """
    from apps.billing.models import Subscription

    today = timezone.localdate()
    starts = [today.replace(day=1)]
    for _ in range(months):
        starts.append((starts[-1] - timedelta(days=1)).replace(day=1))
    starts.reverse()
    runs = []
    rows = _within(
        Subscription.objects.exclude(status="PENDING").filter(
            end_date__gte=starts[0], start_date__lte=today
        ),
        scope,
    ).values_list("member", "start_date", "end_date", "status", "updated_at")
    for member, start, end, status, updated_at in rows:
        if status == "CANCELLED":
            end = min(end, timezone.localdate(updated_at) - timedelta(days=1))
        runs.append((member, start, end))

    def active_on(day: date) -> set[int]:
        return {member for member, start, end in runs if start <= day <= end}

    result = []
    for start in starts:
        last = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        end = min(last, today)
        at_start, at_end = active_on(start), active_on(end)
        kept = len(at_start & at_end)
        result.append(
            {
                "day": start,
                "label": f"{start:%b %Y}",
                "is_current": last >= today,
                "at_start": len(at_start),
                "kept": kept,
                "left": len(at_start) - kept,
                "joined": len(at_end - at_start),
                "percent": round(kept * 100 / len(at_start)) if at_start else None,
            }
        )
    return result


# Payroll


def commission_table(trainers: Iterable, start: date, end: date) -> dict[int, dict]:
    """Commission per trainer id, worked out with the same few queries for all.

    Personal training pays a percent of the price of each completed session. Group
    classes pay a percent of the trainer's hourly rate for the hours taught. A rule
    for the trainer goes before the default rule; without a rule nothing is paid.
    """
    from apps.classes.models import ClassSession
    from apps.training.models import PTSession

    trainers = list(trainers)
    ids = [trainer.pk for trainer in trainers]
    rules: dict[tuple, Decimal] = {}
    for rule in CommissionRule.objects.filter(
        Q(trainer__in=ids) | Q(trainer__isnull=True)
    ).order_by("pk"):
        rules[(rule.trainer_id, rule.applies_to)] = rule.percent

    sessions: dict[int, int] = defaultdict(int)
    pt_value: dict[int, Decimal] = defaultdict(Decimal)
    rows = (
        _between(
            PTSession.objects.filter(trainer__in=ids, status="COMPLETED"),
            "starts_at",
            start,
            end,
        )
        .order_by()
        .values("trainer", "purchase__package")
        .annotate(
            count=Count("id"),
            price=Max("purchase__package__price"),
            size=Max("purchase__package__sessions_count"),
        )
    )
    for row in rows:
        sessions[row["trainer"]] += row["count"]
        pt_value[row["trainer"]] += row["price"] * row["count"] / row["size"]

    classes: dict[int, int] = defaultdict(int)
    minutes: dict[int, Decimal] = defaultdict(Decimal)
    taught = _between(
        ClassSession.objects.filter(
            trainer__in=ids, is_cancelled=False, ends_at__lte=timezone.now()
        ),
        "starts_at",
        start,
        end,
    )
    for trainer, begins, ends in taught.values_list("trainer", "starts_at", "ends_at"):
        classes[trainer] += 1
        minutes[trainer] += int((ends - begins).total_seconds() // 60)

    def percent(trainer_id: int, kind: str) -> Decimal:
        own = rules.get((trainer_id, kind))
        return rules.get((None, kind), Decimal(0)) if own is None else own

    table = {}
    for trainer in trainers:
        pk = trainer.pk
        pt_percent, class_percent = percent(pk, "PT"), percent(pk, "CLASSES")
        class_value = trainer.hourly_rate * minutes[pk] / 60
        pt_pay = _money(pt_value[pk] * pt_percent / 100)
        class_pay = _money(class_value * class_percent / 100)
        table[pk] = {
            "trainer": trainer,
            "sessions": sessions[pk],
            "pt_value": _money(pt_value[pk]),
            "pt_percent": pt_percent,
            "pt_pay": pt_pay,
            "classes": classes[pk],
            "class_hours": round(minutes[pk] / 60, 1),
            "class_percent": class_percent,
            "class_pay": class_pay,
            "total": pt_pay + class_pay,
        }
    return table


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def calculate_commission(trainer, start: date, end: date) -> Decimal:
    """What a trainer earned in commission from start to end, both included."""
    return commission_table([trainer], start, end)[trainer.pk]["total"]


def payroll_rows(start: date, end: date, scope: Scope = None) -> list[dict]:
    from apps.trainers.models import TrainerProfile

    trainers = _within(
        TrainerProfile.objects.filter(user__is_active=True), scope
    ).select_related("user", "branch")
    return list(
        commission_table(
            trainers.order_by("user__first_name", "pk"), start, end
        ).values()
    )


def shift_hours(start: date, end: date, scope: Scope = None) -> list[dict]:
    """Rostered hours per person."""
    totals: dict[int, dict] = {}
    shifts = _within(
        StaffShift.objects.filter(date__range=(start, end)), scope
    ).select_related("staff")
    for shift in shifts:
        row = totals.setdefault(
            shift.staff_id, {"staff": shift.staff, "shifts": 0, "minutes": 0}
        )
        row["shifts"] += 1
        row["minutes"] += (shift.end_time.hour - shift.start_time.hour) * 60 + (
            shift.end_time.minute - shift.start_time.minute
        )
    for row in totals.values():
        row["hours"] = round(row["minutes"] / 60, 1)
    return sorted(totals.values(), key=lambda row: str(row["staff"]))


# CSV


class _Echo:
    """A file that hands back what is written, so csv can feed a stream."""

    def write(self, value):
        return value


def safe_cell(value):
    """Text that a spreadsheet would run as a formula gets a leading apostrophe."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (int, float, Decimal, date)):
        return value
    text = str(value)
    return f"'{text}" if text.lstrip(" ").startswith(FORMULA_STARTS) else text


def export_queryset_csv(
    rows: Iterable, columns: list[tuple[str, Callable]], filename: str
) -> StreamingHttpResponse:
    """Stream rows as a CSV file. columns pairs each heading with a function of a row."""
    if isinstance(rows, QuerySet):
        rows = rows.iterator(chunk_size=500)
    writer = csv.writer(_Echo())

    def lines():
        # The byte order mark tells Excel that names in Hindi are UTF-8.
        yield "\ufeff" + writer.writerow([heading for heading, _ in columns])
        for row in rows:
            yield writer.writerow([safe_cell(value(row)) for _, value in columns])

    response = StreamingHttpResponse(lines(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    return response


# Announcements


def announcement_audience(announcement: Announcement) -> QuerySet:
    """Active users an announcement is meant for."""
    from django.contrib.auth import get_user_model

    users = get_user_model().objects.filter(is_active=True)
    roles = {
        "MEMBERS": ["MEMBER"],
        "TRAINERS": ["TRAINER"],
        "STAFF": ["FRONT_DESK", "BRANCH_MANAGER", "ADMIN"],
    }.get(announcement.audience)
    if roles:
        users = users.filter(role__in=roles)
    if announcement.branch_id:
        users = users.filter(_at_branch(announcement.branch_id))
    return users


def _at_branch(branch_id: int) -> Q:
    return (
        Q(role="MEMBER", member_profile__branch=branch_id)
        | Q(role="TRAINER", trainer_profile__branch=branch_id)
        | Q(
            role__in=["FRONT_DESK", "BRANCH_MANAGER", "ADMIN"],
            home_branch=branch_id,
        )
    )


def user_branch_id(user) -> int | None:
    """The branch a person belongs to, wherever their role keeps it."""
    if user.role == "MEMBER":
        return user.member_profile.branch_id
    if user.role == "TRAINER":
        return user.trainer_profile.branch_id
    return user.home_branch_id


def live_announcements(user) -> QuerySet:
    """Announcements this person should see now."""
    now = timezone.now()
    audience = {"MEMBER": "MEMBERS", "TRAINER": "TRAINERS"}.get(user.role, "STAFF")
    queryset = Announcement.objects.filter(
        is_active=True,
        starts_at__lte=now,
        ends_at__gte=now,
        audience__in=["ALL", audience],
    ).select_related("branch")
    if user.role != "ADMIN":
        queryset = queryset.filter(
            Q(branch__isnull=True) | Q(branch=user_branch_id(user))
        )
    return queryset


@transaction.atomic
def schedule_announcement(announcement: Announcement) -> int:
    """Plan one message per reader for the start time. Returns how many wait.

    Runs again after every change: messages that wait are planned anew, people who
    already have the message do not get it twice.
    """
    from django.urls import reverse

    from apps.notifications.models import Reminder

    prefix = f"announcement:{announcement.pk}:"
    Reminder.objects.filter(dedupe_key__startswith=prefix, sent=False).delete()
    if not announcement.is_active or announcement.ends_at <= timezone.now():
        return 0
    context = {
        "title": announcement.title,
        "message": announcement.body[:300],
        "link": reverse("notifications:list"),
    }
    done = set(
        Reminder.objects.filter(dedupe_key__startswith=prefix).values_list(
            "user", flat=True
        )
    )
    reminders = [
        Reminder(
            user_id=pk,
            template_key="announcement",
            send_at=max(announcement.starts_at, timezone.now()),
            context=context,
            dedupe_key=f"{prefix}{pk}",
        )
        for pk in announcement_audience(announcement).values_list("pk", flat=True)
        if pk not in done
    ]
    Reminder.objects.bulk_create(reminders, batch_size=500)
    return len(reminders)


# Equipment


def reportable_assets(user) -> QuerySet:
    """Machines this person may report: those at their own branch."""
    assets = EquipmentAsset.objects.exclude(status="RETIRED").select_related("branch")
    if user.role == "ADMIN":
        return assets
    return assets.filter(branch=user_branch_id(user))


@transaction.atomic
def report_equipment(ticket: MaintenanceTicket, user) -> MaintenanceTicket:
    """Save a ticket, take the machine out of use and tell the branch's staff."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    from apps.notifications.services import notify

    ticket.reported_by = user
    ticket.save()
    asset = ticket.asset
    asset.status = EquipmentAsset.Status.OUT_OF_ORDER
    asset.save(update_fields=["status", "updated_at"])
    staff = get_user_model().objects.filter(
        role__in=["FRONT_DESK", "BRANCH_MANAGER"],
        home_branch=asset.branch_id,
        is_active=True,
    )
    for person in staff.exclude(pk=user.pk):
        notify(
            person,
            f"Out of order: {asset.name}",
            ticket.description,
            reverse("administration:equipment"),
        )
    return ticket
