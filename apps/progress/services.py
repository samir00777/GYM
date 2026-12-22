"""Body progress and habits: business logic."""

import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, QuerySet
from django.utils import timezone

from apps.exercises.models import Exercise
from apps.workouts.models import SetLog
from apps.workouts.services import with_totals

from .models import BodyMeasurement, Habit, HabitLog, ProgressPhoto, StrengthStandard

DEFAULT_HABITS = [
    ("Water", Decimal("8"), "glasses"),
    ("Sleep", Decimal("8"), "hours"),
    ("Steps", Decimal("8000"), "steps"),
]
LEVELS = ("beginner", "novice", "intermediate", "advanced", "elite")

# One-rep max as a share of bodyweight for each level, for a man of 80 kg and a woman of
# 60 kg. Rough gym guides, not a test norm. Other bodyweights scale by the 2/3 power,
# because strength grows more slowly than weight.
REFERENCE_WEIGHT = {"M": 80, "F": 60}
STANDARD_RATIOS = {
    "barbell-bench-press": {
        "M": (0.50, 0.75, 1.10, 1.50, 1.95),
        "F": (0.25, 0.45, 0.70, 1.00, 1.35),
    },
    "back-squat": {
        "M": (0.75, 1.10, 1.50, 2.05, 2.60),
        "F": (0.45, 0.75, 1.10, 1.55, 2.05),
    },
    "conventional-deadlift": {
        "M": (0.95, 1.35, 1.80, 2.40, 3.00),
        "F": (0.60, 0.90, 1.35, 1.85, 2.40),
    },
    "overhead-press": {
        "M": (0.35, 0.50, 0.70, 0.95, 1.20),
        "F": (0.20, 0.30, 0.45, 0.65, 0.90),
    },
}
BODYWEIGHTS = {"M": range(50, 141, 10), "F": range(40, 121, 10)}

MAX_CSV_ROWS = 1000
# Column titles seen in wearable exports, after lowering and dropping punctuation.
CSV_COLUMNS = {
    "date": ("date", "day", "start date", "activity date"),
    "steps": ("steps", "step count", "total steps", "steps count"),
    "sleep_hours": ("sleep hours", "sleep", "hours slept", "sleep duration hours"),
    "sleep_minutes": (
        "sleep minutes",
        "minutes asleep",
        "sleep duration minutes",
        "sleep min",
    ),
    "weight": ("weight kg", "weight", "body weight kg", "body mass kg"),
}
DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y")
CSV_LIMITS = {"steps": 200000, "sleep": 24, "weight": 400}


# --- Measurements ---------------------------------------------------------------------


def weight_trend(member, days: int = 90) -> list[dict]:
    """Weigh-ins of the last days with their 7-day average, oldest first.

    The average covers the weigh-ins of the seven days up to and including that day.
    """
    start = timezone.localdate() - timedelta(days=days)
    rows = list(
        member.measurements.filter(
            weight_kg__isnull=False, date__gte=start - timedelta(days=6)
        )
        .order_by("date")
        .values_list("date", "weight_kg")
    )
    trend = []
    for day, weight in rows:
        if day < start:
            continue
        window = [w for d, w in rows if day - timedelta(days=6) <= d <= day]
        trend.append(
            {
                "date": day,
                "weight": weight,
                "average": (sum(window) / len(window)).quantize(Decimal("0.1")),
            }
        )
    return trend


def measurement_series(member, field: str, days: int = 90) -> list[dict]:
    """Date and value of one measurement field, oldest first, for a chart."""
    start = timezone.localdate() - timedelta(days=days)
    rows = member.measurements.filter(date__gte=start, **{f"{field}__isnull": False})
    return [
        {"date": day, "value": value}
        for day, value in rows.order_by("date").values_list("date", field)
    ]


@transaction.atomic
def save_measurement(member, day: date, values: dict) -> BodyMeasurement:
    """Add the filled-in values to a day; a second entry that day completes the first.

    The newest weight and body fat also go to the member's profile and open goals.
    """
    values = {name: value for name, value in values.items() if value is not None}
    measurement, _ = BodyMeasurement.objects.update_or_create(
        member=member, date=day, defaults=values
    )
    newer = member.measurements.filter(date__gt=day)
    for field, goal_type in (("weight_kg", "WEIGHT"), ("body_fat_percent", "BODY_FAT")):
        if field not in values or newer.filter(**{f"{field}__isnull": False}).exists():
            continue
        member.goals.filter(goal_type=goal_type, achieved=False).update(
            current_value=values[field]
        )
        if field == "weight_kg":
            member.weight_kg = values[field]
            member.save(update_fields=["weight_kg", "updated_at"])
    return measurement


def photos_visible_to(user, member=None) -> QuerySet:
    """Progress photos of a member: only for them and their active trainer."""
    if user.is_member():
        return ProgressPhoto.objects.filter(member=user.member_profile)
    if user.is_trainer() and member is not None:
        assigned = user.trainer_profile.client_assignments.filter(
            member=member, is_active=True
        )
        if assigned.exists():
            return ProgressPhoto.objects.filter(member=member)
    return ProgressPhoto.objects.none()


# --- Habits ---------------------------------------------------------------------------


def add_default_habits(member) -> None:
    """Give a member water, sleep and steps to start with."""
    for name, target, unit in DEFAULT_HABITS:
        Habit.objects.get_or_create(
            member=member, name=name, defaults={"target": target, "unit": unit}
        )


def habit_week(member, today: date | None = None) -> list[dict]:
    """Each habit with today's value, its last seven days and the share of days met."""
    today = today or timezone.localdate()
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    habits = list(member.habits.all())
    logs = {
        (log.habit_id, log.date): log.value
        for log in HabitLog.objects.filter(habit__in=habits, date__gte=days[0])
    }
    rows = []
    for habit in habits:
        week = []
        for day in days:
            value = logs.get((habit.pk, day))
            met = value is not None and value >= habit.target
            week.append({"date": day, "value": value, "met": met})
        rows.append(
            {
                "habit": habit,
                "today": week[-1],
                "week": week,
                "percent": round(sum(day["met"] for day in week) * 100 / 7),
            }
        )
    return rows


def log_habit(habit: Habit, day: date, value: Decimal) -> HabitLog:
    """Set the value of a habit for one day."""
    log, _ = HabitLog.objects.update_or_create(
        habit=habit, date=day, defaults={"value": value}
    )
    return log


# --- Strength levels ------------------------------------------------------------------


def load_strength_standards() -> int:
    """Create the guide table for the four main lifts. Returns how many rows were added.

    Existing rows are left alone, so edits made in the admin stay.
    """
    exercises = Exercise.objects.filter(slug__in=STANDARD_RATIOS, is_custom=False)
    before = StrengthStandard.objects.count()
    rows = []
    for exercise in exercises:
        for gender, ratios in STANDARD_RATIOS[exercise.slug].items():
            reference = REFERENCE_WEIGHT[gender]
            for bodyweight in BODYWEIGHTS[gender]:
                scale = reference * (bodyweight / reference) ** (2 / 3)
                values = {
                    level: round(ratio * scale)
                    for level, ratio in zip(LEVELS, ratios, strict=True)
                }
                rows.append(
                    StrengthStandard(
                        exercise=exercise,
                        gender=gender,
                        bodyweight_kg=bodyweight,
                        **values,
                    )
                )
    StrengthStandard.objects.bulk_create(rows, ignore_conflicts=True)
    return StrengthStandard.objects.count() - before


def strength_level(member, exercise, gender: str = "") -> dict | None:
    """Where the member's best lift stands on the guide table.

    Uses the table row closest to their bodyweight. None when the member's gender or
    weight is unknown or the lift has no table. Otherwise {"exercise", "standard",
    "one_rep_max", "level", "steps", "next_level", "next_value", "percent"}; with
    nothing logged yet one_rep_max and level are None.
    """
    gender = gender or member.user.gender
    if gender not in ("F", "M") or not member.weight_kg:
        return None
    standards = StrengthStandard.objects.filter(exercise=exercise, gender=gender)
    standard = min(
        standards,
        key=lambda row: abs(row.bodyweight_kg - member.weight_kg),
        default=None,
    )
    if standard is None:
        return None
    best = member.personal_records.filter(
        exercise=exercise, record_type="ONE_RM"
    ).aggregate(best=Max("value"))["best"]
    steps = [
        {
            "name": level.capitalize(),
            "value": getattr(standard, level),
            "reached": best is not None and best >= getattr(standard, level),
        }
        for level in LEVELS
    ]
    following = next((step for step in steps if not step["reached"]), None)
    return {
        "exercise": exercise,
        "standard": standard,
        "one_rep_max": best,
        "level": None if best is None else standard.level_for(best),
        "steps": steps,
        "next_level": following["name"] if following else None,
        "next_value": following["value"] if following else None,
        "percent": min(100, round((best or 0) * 100 / standard.elite)),
    }


# --- Wearable import ------------------------------------------------------------------


def _column_map(header: list[str]) -> dict[str, int]:
    """Position of each column we know, by its title."""
    plain = [
        " ".join("".join(c if c.isalnum() else " " for c in title.lower()).split())
        for title in header
    ]
    return {
        name: plain.index(title)
        for name, titles in CSV_COLUMNS.items()
        for title in titles
        if title in plain
    }


def _csv_date(text: str) -> date | None:
    # Exports often add a time: "2026-12-01 00:00:00" or "2026-12-01T00:00".
    text = text.strip().replace("T", " ") if "T" in text else text.strip()
    for form in DATE_FORMATS:
        for candidate in (text, text.split(" ")[0]):
            try:
                return datetime.strptime(candidate, form).date()
            except ValueError:
                continue
    return None


def _csv_number(text: str, limit: int) -> Decimal | None:
    try:
        number = Decimal(text.strip().replace(",", ""))
    except InvalidOperation:
        return None
    if not number.is_finite() or not 0 < number <= limit:
        return None
    return number.quantize(Decimal("0.1"))


@transaction.atomic
def import_wearable_csv(member, upload) -> dict:
    """Read steps, sleep and weight per day from a CSV export.

    Steps and sleep become habit logs, weight becomes a measurement. Importing a file
    twice changes nothing. Returns {"days", "steps", "sleep", "weight", "skipped"},
    where skipped lists row numbers without a usable date or number. Raises
    ValidationError when the file cannot be used at all.
    """
    upload.seek(0)
    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationError("Save the file as CSV with UTF-8 text.") from None
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        raise ValidationError("This file is not a readable CSV.") from None
    columns = _column_map(rows[0]) if rows else {}
    if "date" not in columns or len(columns) < 2:
        raise ValidationError(
            "The first row needs a Date column and at least one of Steps, Sleep hours "
            "or Weight kg."
        )
    if len(rows) - 1 > MAX_CSV_ROWS:
        raise ValidationError(f"Import up to {MAX_CSV_ROWS} rows at a time.")

    days: dict[date, dict[str, Decimal]] = {}
    skipped = []
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue

        def cell(name, row=row):
            index = columns.get(name)
            return row[index] if index is not None and index < len(row) else ""

        day = _csv_date(cell("date"))
        values = {
            "steps": _csv_number(cell("steps"), CSV_LIMITS["steps"]),
            "sleep": _csv_number(cell("sleep_hours"), CSV_LIMITS["sleep"]),
            "weight": _csv_number(cell("weight"), CSV_LIMITS["weight"]),
        }
        minutes = _csv_number(cell("sleep_minutes"), CSV_LIMITS["sleep"] * 60)
        if values["sleep"] is None and minutes is not None:
            values["sleep"] = (minutes / 60).quantize(Decimal("0.1"))
        if values["weight"] is not None and values["weight"] < 20:
            values["weight"] = None
        values = {name: value for name, value in values.items() if value is not None}
        if day is None or day > timezone.localdate() or not values:
            skipped.append(number)
            continue
        days.setdefault(day, {}).update(values)

    result = {"days": len(days), "steps": 0, "sleep": 0, "weight": 0}
    targets = {
        name.lower(): (name, target, unit) for name, target, unit in DEFAULT_HABITS
    }
    for kind in ("steps", "sleep"):
        logged = {day: row[kind] for day, row in days.items() if kind in row}
        if not logged:
            continue
        name, target, unit = targets[kind]
        habit = member.habits.filter(name__iexact=name).first()
        if habit is None:
            habit = member.habits.create(name=name, target=target, unit=unit)
        for day, value in logged.items():
            log_habit(habit, day, value)
        result[kind] = len(logged)
    # Oldest first, so the profile ends up with the newest weight.
    for day, row in sorted(days.items()):
        if "weight" in row:
            save_measurement(member, day, {"weight_kg": row["weight"]})
            result["weight"] += 1
    return {**result, "skipped": skipped}


# --- Monthly recap --------------------------------------------------------------------


def _longest_run(days: set[date]) -> int:
    longest = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        longest, previous = max(longest, run), day
    return longest


def build_monthly_recap(member, year: int, month: int) -> dict:
    """The numbers of one month: workouts, minutes, kilos, records, streak and visits.

    streak is the longest run of days in a row with a workout or a visit that month.
    """
    sessions = list(
        with_totals(
            member.workout_sessions.filter(
                ended_at__isnull=False,
                started_at__year=year,
                started_at__month=month,
            )
        )
    )
    training_days = {timezone.localdate(session.started_at) for session in sessions}
    visit_days = {
        timezone.localdate(moment)
        for moment in member.checkins.filter(
            checked_in_at__year=year, checked_in_at__month=month
        ).values_list("checked_in_at", flat=True)
    }
    names = SetLog.objects.filter(
        session__in=[session.pk for session in sessions]
    ).values_list("exercise__name", flat=True)
    favourite = Counter(names).most_common(1)
    record_sets = SetLog.objects.filter(
        session__in=[session.pk for session in sessions], is_pr=True
    )
    return {
        "month": date(year, month, 1),
        "workouts": len(sessions),
        "minutes": sum(session.duration_minutes() for session in sessions),
        "volume_kg": sum((session.volume or 0 for session in sessions), Decimal(0)),
        "records": record_sets.count(),
        "streak": _longest_run(training_days | visit_days),
        "visits": len(visit_days),
        "top_exercise": favourite[0][0] if favourite else "",
    }
