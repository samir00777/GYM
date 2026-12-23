import base64
import hmac
import secrets
from collections import Counter
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Max, Q
from django.db.models.functions import ExtractHour, TruncDate
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core import ratelimit

from .models import (
    AccessPIN,
    CheckIn,
    KioskDevice,
    KioskPairingCode,
    OccupancySnapshot,
)

PIN_TRIES = 5
PIN_LOCK_SECONDS = 15 * 60
WRONG_PIN = "The member code or PIN is wrong."
FORECAST_WEEKS = 8
DAYTIME = range(5, 23)
TRIAL_PREFIX = "TRIAL-"
CODE_PREFIX, CODE_SECONDS = "GFQ1.", 30
# Without letters and digits that look alike.
CODE_LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


# Checking in


def check_in_member(member, branch, method: str) -> CheckIn:
    """Let a member in, or check them out when they are already inside this branch.

    The visit that comes back has checked_out_at set after a check-out. Raises
    ValidationError with the reason when the member may not come in.
    """
    from apps.members.models import MemberProfile

    with transaction.atomic():
        MemberProfile.objects.select_for_update().get(pk=member.pk)
        inside = member.checkins.filter(checked_out_at__isnull=True).first()
        if inside and inside.branch_id == branch.pk:
            inside.check_out()
            return inside
        _check_access(member, branch)
        if inside:
            inside.check_out()
        visit = CheckIn.objects.create(member=member, branch=branch, method=method)
        _update_community(member)
    return visit


def _check_access(member, branch) -> None:
    """A membership that covers the branch, or something booked here for today."""
    from apps.billing.services import membership_for
    from apps.members.services import check_guardian

    if not member.user.is_active:
        raise ValidationError("This account is closed. Ask the branch manager.")
    check_guardian(member)
    try:
        membership_for(member, branch)
    except ValidationError:
        if not _has_visit_booked(member, branch):
            raise


def _has_visit_booked(member, branch) -> bool:
    """A class paid with a credit, or a PT session, opens the door without a plan."""
    now = timezone.now()
    today = timezone.localdate()
    return (
        member.class_bookings.filter(
            status__in=["BOOKED", "ATTENDED"],
            session__studio__branch=branch,
            session__is_cancelled=False,
            session__starts_at__date=today,
            session__ends_at__gt=now,
        ).exists()
        or member.pt_sessions.filter(
            status="CONFIRMED", branch=branch, starts_at__date=today, ends_at__gt=now
        ).exists()
    )


def _update_community(member) -> None:
    from apps.community.services import (
        award_badges,
        recalculate_challenge_scores,
        update_streak,
    )

    update_streak(member)
    award_badges(member)
    recalculate_challenge_scores(member)


def check_in_trial(code: str, branch) -> CheckIn:
    """Redeem a trial pass at the desk. The same code checks the visitor out again."""
    from apps.enquiries.models import Enquiry, TrialPass

    with transaction.atomic():
        trial = (
            TrialPass.objects.select_for_update()
            .select_related("branch", "enquiry")
            .filter(code__iexact=code.strip())
            .first()
        )
        if trial is None:
            raise ValidationError("No trial pass has this code.")
        inside = trial.checkins.filter(
            checked_out_at__isnull=True, branch=branch
        ).first()
        if inside:
            inside.check_out()
            return inside
        if trial.used:
            raise ValidationError("This trial pass has been used already.")
        if trial.branch_id != branch.pk:
            raise ValidationError(f"This trial pass is for {trial.branch}.")
        if not trial.redeem():
            raise ValidationError(
                f"This trial pass is for {trial.valid_on:%d %b %Y}, not for today."
            )
        lead = trial.enquiry
        if lead.status not in (Enquiry.Status.CONVERTED, Enquiry.Status.TRIAL):
            lead.status = Enquiry.Status.TRIAL
            lead.save(update_fields=["status", "updated_at"])
        return CheckIn.objects.create(
            trial_pass=trial, branch=branch, method=CheckIn.Method.TRIAL
        )


# The changing QR code. static/js/checkin-code.js makes the same text on the phone.


def checkin_key(member) -> str:
    text = f"{member.pk}.{member.code_version}"
    return salted_hmac("attendance.checkin", text, algorithm="sha256").hexdigest()


def _signature(member, step: int) -> str:
    digest = hmac.digest(
        checkin_key(member).encode(), f"{member.pk}.{step}".encode(), "sha256"
    )
    return base64.b32encode(digest[:10]).decode()


def make_checkin_token(member, now: datetime | None = None) -> str:
    """The code of this half minute: GFQ1.<member>.<step>.<signature>"""
    step = int((now or timezone.now()).timestamp()) // CODE_SECONDS
    return f"{CODE_PREFIX}{member.pk}.{step}.{_signature(member, step)}"


def read_checkin_token(text: str, now: datetime | None = None):
    """The member of a changing code. A picture of it stops working after a minute."""
    from apps.members.models import MemberProfile

    wrong = ValidationError("This is not a GainzFit code. Ask for the member code.")
    parts = text.removeprefix(CODE_PREFIX).split(".")
    if len(parts) != 3 or not all(
        part.isascii() and part.isdigit() and len(part) < 16 for part in parts[:2]
    ):
        raise wrong
    member = (
        MemberProfile.objects.select_related("user").filter(pk=int(parts[0])).first()
    )
    step = int(parts[1])
    if member is None or not constant_time_compare(_signature(member, step), parts[2]):
        raise wrong
    current = int((now or timezone.now()).timestamp()) // CODE_SECONDS
    if abs(current - step) > 1:
        raise ValidationError(
            "This code is too old. Open the check-in code on the phone again."
        )
    return member


def check_in_token(token: str, branch) -> CheckIn:
    """Check in whatever the camera read: a member's code, a card or a trial pass."""
    token = (token or "").strip()
    if token.upper().startswith(TRIAL_PREFIX):
        return check_in_trial(token, branch)
    member = (
        read_checkin_token(token)
        if token.startswith(CODE_PREFIX)
        else _member_of_card(token)
    )
    return check_in_member(member, branch, CheckIn.Method.QR)


def _member_of_card(token: str):
    from apps.members.models import MemberProfile

    member = (
        MemberProfile.objects.select_related("user").filter(qr_token=token).first()
        if token
        else None
    )
    if member is None:
        raise ValidationError("This is not a GainzFit code. Ask for the member code.")
    if not member.has_card:
        raise ValidationError(
            "This card is blocked. Open the check-in code on the phone, or ask the "
            "front desk."
        )
    return member


def issue_card(member) -> None:
    """A new printed code. The card before it stops working."""
    from apps.members.models import new_qr_token

    member.qr_token, member.has_card = new_qr_token(), True
    member.save(update_fields=["qr_token", "has_card", "updated_at"])
    _log_card(member, "issued")


def block_card(member) -> None:
    member.has_card = False
    member.save(update_fields=["has_card", "updated_at"])
    _log_card(member, "blocked")


def _log_card(member, state: str) -> None:
    from apps.administration.services import log_action

    log_action("UPDATE", "MemberProfile", member.pk, {"card": state})


def booking_today(member, branch):
    """The next class the member has booked here today, for the greeting."""
    now = timezone.now()
    return (
        member.class_bookings.filter(
            status="BOOKED",
            session__studio__branch=branch,
            session__is_cancelled=False,
            session__starts_at__date=timezone.localdate(),
            session__ends_at__gt=now,
        )
        .select_related("session__class_type")
        .order_by("session__starts_at")
        .first()
    )


# Kiosk tablets


def create_pairing_code(device: KioskDevice) -> str:
    """Eight characters for the tablet. Older codes of this device stop working."""
    code = "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
    with transaction.atomic():
        KioskPairingCode.objects.filter(
            Q(device=device) | Q(expires_at__lte=timezone.now())
        ).delete()
        KioskPairingCode.objects.create(
            device=device,
            code_hash=KioskPairingCode.hash(code),
            expires_at=timezone.now() + KioskPairingCode.LIFETIME,
        )
    return f"{code[:4]}-{code[4:]}"


def pair_kiosk(code: str) -> tuple[KioskDevice, str]:
    """Use a code. Returns the device and the text for its cookie."""
    with transaction.atomic():
        found = (
            KioskPairingCode.objects.select_for_update()
            .filter(code_hash=KioskPairingCode.hash(code))
            .select_related("device__branch")
            .first()
        )
        if found is None or not found.is_valid():
            raise ValidationError("This code is wrong or older than 10 minutes.")
        device = found.device
        found.delete()
        return device, f"{device.pk}.{device.new_token()}"


def find_kiosk(cookie: str) -> KioskDevice | None:
    """The tablet this cookie belongs to, when nobody has blocked it."""
    pk, _, token = (cookie or "").partition(".")
    if not (pk.isascii() and pk.isdigit() and len(pk) < 16):
        return None
    device = KioskDevice.objects.select_related("branch").filter(pk=int(pk)).first()
    if device is None or not device.check_token(token):
        return None
    now = timezone.now()
    if device.last_seen_at is None or device.last_seen_at < now - timedelta(seconds=30):
        KioskDevice.objects.filter(pk=device.pk).update(last_seen_at=now)
    return device


def visible_kiosks(user):
    devices = KioskDevice.objects.select_related("branch")
    return devices if user.role == "ADMIN" else devices.filter(branch=user.home_branch)


def check_in_code(code: str, branch) -> CheckIn:
    """Check in a typed member code or trial pass code."""
    if code.strip().upper().startswith(TRIAL_PREFIX):
        return check_in_trial(code, branch)
    member = find_member(code)
    if member is None:
        raise ValidationError("No member has this code.")
    return check_in_member(member, branch, CheckIn.Method.MANUAL)


def normalise_code(code: str) -> str:
    """GF-000123 from "gf-000123", "GF 123" or "123". Trial codes keep their form."""
    code = (code or "").strip().upper()
    if code.startswith(TRIAL_PREFIX):
        return code
    digits = code.removeprefix("GF").strip(" -")
    return f"GF-{int(digits):06d}" if digits.isdecimal() and len(digits) < 10 else code


def find_member(code: str):
    from apps.members.models import MemberProfile

    return (
        MemberProfile.objects.select_related("user", "branch")
        .filter(member_code=normalise_code(code))
        .first()
    )


# PIN


def set_pin(member, pin: str) -> None:
    access, _ = AccessPIN.objects.get_or_create(member=member)
    access.set_pin(pin)


def member_for_pin(code: str, pin: str):
    """The member with this code and PIN. Five wrong tries lock the code for 15 minutes.

    Unknown codes behave the same, so the kiosk does not tell which codes exist.
    """
    code = normalise_code(code)
    if ratelimit.is_blocked("pin", code):
        raise ValidationError(_locked())
    member = find_member(code)
    access = AccessPIN.objects.filter(member=member).first() if member else None
    if access and access.check_pin(pin):
        ratelimit.clear("pin", code)
        return member
    if ratelimit.hit("pin", code, PIN_TRIES, PIN_LOCK_SECONDS) >= PIN_TRIES:
        ratelimit.block("pin", code, PIN_LOCK_SECONDS)
        raise ValidationError(_locked())
    raise ValidationError(WRONG_PIN)


def _locked() -> str:
    return "Too many wrong tries. Wait 15 minutes or ask the front desk."


# Crowd


def current_occupancy(branch) -> dict:
    """People inside now. level is "green" below 50%, "amber" up to 80%, then "red"."""
    count = branch.checkins.filter(checked_out_at__isnull=True).count()
    percent = min(100, round(count * 100 / branch.capacity))
    level = "green" if percent < 50 else "amber" if percent <= 80 else "red"
    return {
        "count": count,
        "capacity": branch.capacity,
        "percent": percent,
        "level": level,
    }


def open_hours(branch, weekday: int) -> range:
    """Hours of the day the branch is open; every hour of a 24x7 branch."""
    if branch.is_24x7:
        return range(24)
    hours = (branch.opening_hours or {}).get(str(weekday))
    if hours is None:
        return DAYTIME if not branch.opening_hours else range(0)
    opens, closes = int(hours[0][:2]), int(hours[1][:2])
    return range(opens, closes if hours[1].endswith("00") else closes + 1)


def busy_hours_forecast(branch, weekday: int) -> list[dict]:
    """Average check-ins per opening hour on this weekday (0 = Monday), last 8 weeks.

    A younger branch is averaged over the weeks it has data for.
    """
    today = timezone.localdate()
    since = _midnight(today - timedelta(weeks=FORECAST_WEEKS))
    visits = branch.checkins.filter(
        checked_in_at__gte=since, checked_in_at__lt=_midnight(today)
    )
    first = visits.order_by("checked_in_at").first()
    weeks = 1
    if first:
        days = (today - timezone.localdate(first.checked_in_at)).days
        weeks = max(1, min(FORECAST_WEEKS, -(-days // 7)))
    counts = dict(
        visits.filter(checked_in_at__week_day=(weekday + 1) % 7 + 1)
        .annotate(hour=ExtractHour("checked_in_at"))
        .order_by()
        .values_list("hour")
        .annotate(total=Count("pk"))
    )
    return [
        {"hour": hour, "average": round(counts.get(hour, 0) / weeks, 1)}
        for hour in open_hours(branch, weekday)
    ]


def _midnight(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, time.min))


def best_hours(forecast: list[dict]) -> list[int]:
    """The three quietest daytime hours, or nothing without any data."""
    if not any(row["average"] for row in forecast):
        return []
    daytime = [row for row in forecast if row["hour"] in DAYTIME]
    quietest = sorted(daytime, key=lambda row: (row["average"], row["hour"]))[:3]
    return sorted(row["hour"] for row in quietest)


def take_occupancy_snapshot(branch) -> OccupancySnapshot:
    """Remember how many people are inside now."""
    return OccupancySnapshot.objects.create(
        branch=branch, count=current_occupancy(branch)["count"]
    )


def inside_today(branch) -> dict[int, int]:
    """Most people inside per hour of today, from the stored snapshots."""
    snapshots = branch.snapshots.filter(taken_at__gte=_midnight(timezone.localdate()))
    return dict(
        snapshots.annotate(hour=ExtractHour("taken_at"))
        .order_by()
        .values_list("hour")
        .annotate(most=Max("count"))
    )


def close_forgotten_visits() -> int:
    """Check out visits that are still open after VISIT_AUTO_CHECKOUT_HOURS."""
    limit = timedelta(hours=settings.VISIT_AUTO_CHECKOUT_HOURS)
    forgotten = CheckIn.objects.filter(
        checked_out_at__isnull=True, checked_in_at__lte=timezone.now() - limit
    )
    for visit in forgotten:
        visit.checked_out_at = visit.checked_in_at + limit
        visit.save(update_fields=["checked_out_at", "updated_at"])
    return len(forgotten)


# A member's own visits


def visits_by_day(member, since: date) -> Counter:
    return Counter(
        dict(
            member.checkins.filter(checked_in_at__gte=_midnight(since))
            .annotate(day=TruncDate("checked_in_at"))
            .order_by()
            .values_list("day")
            .annotate(total=Count("pk"))
        )
    )


def attendance_streak(member) -> int:
    """Days in a row with a visit, up to today or yesterday."""
    days = set(
        member.checkins.annotate(day=TruncDate("checked_in_at"))
        .order_by()
        .values_list("day", flat=True)
        .distinct()
    )
    day = timezone.localdate()
    if day not in days:
        day -= timedelta(days=1)
    streak = 0
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def attendance_calendar(member, weeks: int = 18) -> list[list[dict]]:
    """Weeks (Monday first, this week last) of days with their number of visits."""
    today = timezone.localdate()
    first = today - timedelta(days=today.weekday(), weeks=weeks - 1)
    visits = visits_by_day(member, first)
    return [
        [
            {
                "date": day,
                "visits": visits.get(day, 0),
                "is_future": day > today,
            }
            for day in (
                first + timedelta(weeks=week, days=offset) for offset in range(7)
            )
        ]
        for week in range(weeks)
    ]
