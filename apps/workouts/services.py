"""Workout logger: business logic."""

import calendar
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from math import ceil

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, Max, OuterRef, QuerySet, Subquery, Sum
from django.utils import timezone

from .models import PersonalRecord, RestTimerPreset, SetLog, WorkoutSession

DEFAULT_REST = 90
# Estimates from long sets say little about strength, so they set no 1RM record.
MAX_REPS_FOR_1RM = 12
# An open workout older than this was forgotten, not paused.
FORGOTTEN_AFTER = timedelta(hours=12)
# Sets logged offline may still arrive this long after a workout was finished.
SYNC_WINDOW = timedelta(days=2)
MAX_SYNC_ROWS = 500


# --- Strength maths -------------------------------------------------------------------


def epley_1rm(weight, reps: int) -> Decimal:
    """Estimated one-rep max by Epley: weight x (1 + reps / 30)."""
    weight = Decimal(str(weight or 0))
    if reps < 1 or weight <= 0:
        return Decimal("0.00")
    if reps == 1:
        return weight.quantize(Decimal("0.01"))
    return (weight * (30 + reps) / 30).quantize(Decimal("0.01"), ROUND_HALF_UP)


def reps_in_reserve(rir, rpe, set_type: str) -> Decimal | None:
    """How many more reps were possible, from RIR, RPE or a set to failure."""
    if rir is not None:
        return Decimal(rir)
    if rpe is not None:
        return 10 - Decimal(rpe)
    return Decimal(0) if set_type == SetLog.SetType.FAILURE else None


def next_weight(weight: Decimal, reserve: Decimal | None) -> Decimal:
    """2.5% more after RIR 3 or higher, 5% less after RIR 0, else the same.

    Rounded to half a kilo, and always a real change when there is one.
    """
    if reserve is None or 0 < reserve < 3:
        return weight
    half = Decimal("0.5")
    if reserve >= 3:
        change = max(half, weight * Decimal("0.025"))
    else:
        change = -max(half, weight * Decimal("0.05"))
    steps = ((weight + change) / half).quantize(Decimal(1), ROUND_HALF_UP)
    return max(half, steps * half)


def _last_sets(member, exercise=None) -> QuerySet:
    """Working sets of the last finished workout each exercise appeared in."""
    sets = SetLog.objects.filter(
        session__member=member, session__ended_at__isnull=False
    ).exclude(set_type=SetLog.SetType.WARM_UP)
    if exercise is not None:
        sets = sets.filter(exercise=exercise)
    latest = sets.filter(exercise=OuterRef("exercise")).order_by(
        "-session__started_at", "-session_id"
    )
    return (
        sets.filter(session=Subquery(latest.values("session")[:1]))
        .select_related("session")
        .order_by("created_at", "id")
    )


def _suggestion(sets: list[SetLog]) -> Decimal | None:
    """Next weight from the heaviest set; the hardest one if several tie."""
    top = max((one.weight_kg for one in sets), default=Decimal(0))
    if top <= 0:
        return None
    reserves = [
        reserve
        for one in sets
        if one.weight_kg == top
        and (reserve := reps_in_reserve(one.rir, one.rpe, one.set_type)) is not None
    ]
    return next_weight(top, min(reserves, default=None))


def suggest_next_weight(member, exercise) -> Decimal | None:
    """Weight for the next workout with this exercise; None without a weighted set."""
    return _suggestion(list(_last_sets(member, exercise)))


def exercise_history(member) -> dict[int, dict]:
    """Last performance and suggested weight, for every exercise the member has done."""
    grouped: dict[int, list[SetLog]] = {}
    for one in _last_sets(member):
        grouped.setdefault(one.exercise_id, []).append(one)
    return {
        exercise_id: {
            "date": timezone.localdate(sets[0].session.started_at),
            "sets": sets,
            "suggestion": _suggestion(sets),
        }
        for exercise_id, sets in grouped.items()
    }


# --- Records --------------------------------------------------------------------------


def current_records(member) -> QuerySet:
    """The standing record per exercise and type (older, beaten ones left out)."""
    better = PersonalRecord.objects.filter(
        member=OuterRef("member"),
        exercise=OuterRef("exercise"),
        record_type=OuterRef("record_type"),
        value__gt=OuterRef("value"),
    )
    return (
        PersonalRecord.objects.filter(member=member)
        .exclude(Exists(better))
        .select_related("exercise__primary_muscle")
    )


def detect_personal_records(set_log: SetLog) -> list[PersonalRecord]:
    """Save what this set beats and mark the set. Returns the beaten records.

    The first weighted set of an exercise only sets the mark to beat. Warm-ups and sets
    without weight never count.
    """
    beaten: list[PersonalRecord] = []
    if set_log.set_type != SetLog.SetType.WARM_UP and set_log.weight_kg > 0:
        types = PersonalRecord.RecordType
        values = {types.MAX_WEIGHT: set_log.weight_kg}
        if set_log.reps <= MAX_REPS_FOR_1RM:
            values[types.ONE_RM] = epley_1rm(set_log.weight_kg, set_log.reps)
        member = set_log.session.member
        for record_type, value in values.items():
            best = PersonalRecord.objects.filter(
                member=member, exercise=set_log.exercise, record_type=record_type
            ).aggregate(best=Max("value"))["best"]
            if best is not None and value <= best:
                continue
            record = PersonalRecord.objects.create(
                member=member,
                exercise=set_log.exercise,
                record_type=record_type,
                value=value,
                achieved_on=timezone.localdate(set_log.session.started_at),
                set_log=set_log,
            )
            if best is not None:
                beaten.append(record)
    if set_log.is_pr != bool(beaten):
        set_log.is_pr = bool(beaten)
        set_log.save(update_fields=["is_pr", "updated_at"])
    return beaten


# --- During a workout -----------------------------------------------------------------


def visible_sessions(user) -> QuerySet:
    """A member's own workouts; for a trainer, those of active clients."""
    sessions = WorkoutSession.objects.select_related("member__user", "program_day")
    if user.is_member():
        return sessions.filter(member=user.member_profile)
    if user.is_trainer():
        clients = user.trainer_profile.client_assignments.filter(is_active=True)
        return sessions.filter(
            member__in=clients.values("member"), ended_at__isnull=False
        )
    return sessions.none()


def close_forgotten(session: WorkoutSession) -> None:
    """End a workout nobody finished at its last set, or drop it if it is empty."""
    last = session.sets.aggregate(last=Max("created_at"))["last"]
    if last is None:
        session.delete()
        return
    session.effort_points = calculate_effort_points(session)
    session.ended_at = last
    session.save()


@transaction.atomic
def start_workout(member, program_day=None) -> tuple[WorkoutSession, bool]:
    """Open a workout. Returns (session, created); an open one is reused."""
    for session in member.workout_sessions.filter(ended_at__isnull=True):
        if timezone.now() - session.started_at < FORGOTTEN_AFTER:
            return session, False
        close_forgotten(session)
    session = WorkoutSession.objects.create(
        member=member,
        program_day=program_day,
        title=program_day.title if program_day else "Workout",
    )
    return session, True


@transaction.atomic
def log_set(set_log: SetLog, rest_seconds: int | None = None) -> list[PersonalRecord]:
    """Save one set, number it and check for records. Returns the beaten records."""
    session = set_log.session
    set_log.set_number = session.sets.filter(exercise=set_log.exercise).count() + 1
    set_log.save()
    if rest_seconds:
        remember_rest(session.member, set_log.exercise, rest_seconds)
    return detect_personal_records(set_log)


@transaction.atomic
def remove_set(set_log: SetLog) -> None:
    """Delete a set logged by mistake, with any record it set."""
    session, exercise = set_log.session, set_log.exercise
    PersonalRecord.objects.filter(set_log__session=session, exercise=exercise).delete()
    set_log.delete()
    # Without the deleted set, another set of this workout may hold the record.
    remaining = session.sets.filter(exercise=exercise)
    for number, other in enumerate(remaining, start=1):
        if other.set_number != number:
            other.set_number = number
            other.save(update_fields=["set_number", "updated_at"])
        other.session = session
        detect_personal_records(other)


@transaction.atomic
def discard_workout(session: WorkoutSession) -> None:
    """Delete an open workout with its sets and the records they set."""
    PersonalRecord.objects.filter(set_log__session=session).delete()
    session.delete()


def remember_rest(member, exercise, seconds: int) -> None:
    """Keep the rest time a member chose for an exercise."""
    RestTimerPreset.objects.update_or_create(
        member=member, exercise=exercise, defaults={"seconds": seconds}
    )


def session_plan(session: WorkoutSession) -> list[dict]:
    """The program day behind a workout: what to do and how many sets are done.

    Exercises that load an injured muscle come swapped; ones without a safe swap are
    left out.
    """
    if session.program_day is None:
        return []
    from apps.programs.services import day_plan

    done = dict(
        session.sets.exclude(set_type=SetLog.SetType.WARM_UP)
        .order_by()
        .values_list("exercise")
        .annotate(Count("id"))
    )
    return [
        {**line, "done": done.get(line["exercise"].pk, 0)}
        for line in day_plan(session.program_day, session.member)
    ]


def _number(value) -> str:
    """12.50 -> '12.5' and 60.00 -> '60'."""
    return f"{Decimal(value).normalize():f}"


def _set_text(one: SetLog) -> str:
    text = f"{_number(one.weight_kg)} kg x {one.reps}" if one.weight_kg else None
    text = text or f"{one.reps} reps"
    if one.rir is not None:
        text += f", RIR {one.rir}"
    elif one.rpe is not None:
        text += f", RPE {_number(one.rpe)}"
    return text


def logger_data(session: WorkoutSession, plan: list[dict]) -> dict:
    """What the logger script needs to work without a connection.

    exercises maps an exercise id to its last sets, suggested weight, best estimated
    one-rep max and rest time.
    """
    member = session.member
    presets = dict(member.rest_presets.values_list("exercise_id", "seconds"))
    general = presets.pop(None, DEFAULT_REST)
    data: dict[int, dict] = {}
    for exercise_id, past in exercise_history(member).items():
        suggestion = past["suggestion"]
        data[exercise_id] = {
            "date": f"{past['date']:%d %b}",
            "sets": [_set_text(one) for one in past["sets"]],
            "suggestion": None if suggestion is None else _number(suggestion),
        }
    best = current_records(member).filter(record_type=PersonalRecord.RecordType.ONE_RM)
    for exercise_id, value in best.values_list("exercise_id", "value"):
        data.setdefault(exercise_id, {})["best"] = _number(value)
    for line in plan:
        row, item = data.setdefault(line["exercise"].pk, {}), line["item"]
        row["rest"] = item.rest_seconds or general
        row["reps"] = item.reps
    for exercise_id, seconds in presets.items():
        data.setdefault(exercise_id, {})["rest"] = seconds
    return {"member": member.pk, "rest": general, "exercises": data}


# --- After a workout ------------------------------------------------------------------


def calculate_effort_points(session: WorkoutSession) -> int:
    """1 point per working set, 2 when it ended at RIR 2, 3 at RIR 1 or less."""
    points = 0
    sets = session.sets.exclude(set_type=SetLog.SetType.WARM_UP)
    for rir, rpe, set_type in sets.values_list("rir", "rpe", "set_type"):
        reserve = reps_in_reserve(rir, rpe, set_type)
        points += 1
        if reserve is not None:
            points += (reserve <= 2) + (reserve <= 1)
    return points


@transaction.atomic
def finish_workout(session: WorkoutSession) -> bool:
    """Close a workout with its effort points. False if it was already closed."""
    session.effort_points = calculate_effort_points(session)
    return session.finish()


def muscle_volume_heatmap(member_or_session, days: int = 7) -> dict:
    """Sets per muscle in one workout, or in a member's last days.

    A set counts fully for the main muscle and half for each helper. Returns
    {"levels": {muscle slug: 1 to 4}, "rows": [{"name", "slug", "sets", "level",
    "percent"}]}. The rows are muscle groups with the most trained one first; levels
    holds the single muscles and feeds exercises/_body_map.html as heat.
    """
    from apps.exercises.models import Exercise
    from apps.exercises.services import muscles_by_group, muscles_worked

    sets = SetLog.objects.exclude(set_type=SetLog.SetType.WARM_UP)
    if isinstance(member_or_session, WorkoutSession):
        sets = sets.filter(session=member_or_session)
    else:
        sets = sets.filter(
            session__member=member_or_session,
            session__started_at__gte=timezone.now() - timedelta(days=days),
        )
    counts = dict(sets.order_by().values_list("exercise").annotate(Count("id")))
    exercises = (
        Exercise.objects.filter(pk__in=counts)
        .select_related("primary_muscle")
        .prefetch_related("synergists", "targets", "assists")
    )
    by_group = muscles_by_group()
    single: dict[str, Decimal] = {}
    totals: dict[tuple[str, str], Decimal] = {}
    for exercise in exercises:
        for slug, level in muscles_worked(exercise, by_group).items():
            share = Decimal(level) / 4 * counts[exercise.pk]
            single[slug] = single.get(slug, Decimal(0)) + share
        shares = [(exercise.primary_muscle, Decimal(1))]
        shares += [(muscle, Decimal("0.5")) for muscle in exercise.synergists.all()]
        for muscle, share in shares:
            key = (muscle.slug, muscle.name)
            totals[key] = totals.get(key, Decimal(0)) + share * counts[exercise.pk]
    most = max(totals.values(), default=Decimal(1))
    rows = [
        {
            "slug": slug,
            "name": name,
            "sets": total,
            "level": ceil(total * 4 / most),
            "percent": round(total * 100 / most),
        }
        for (slug, name), total in sorted(
            totals.items(), key=lambda entry: (-entry[1], entry[0])
        )
    ]
    peak = max(single.values(), default=Decimal(1))
    levels = {slug: ceil(total * 4 / peak) for slug, total in single.items()}
    return {"levels": levels, "rows": rows}


def _best_by_session(member, exercise=None, since: date | None = None) -> dict:
    """{exercise_id: {day: best estimated one-rep max}} from finished workouts."""
    sets = SetLog.objects.filter(
        session__member=member,
        session__ended_at__isnull=False,
        weight_kg__gt=0,
        reps__lte=MAX_REPS_FOR_1RM,
    ).exclude(set_type=SetLog.SetType.WARM_UP)
    if exercise is not None:
        sets = sets.filter(exercise=exercise)
    if since is not None:
        sets = sets.filter(session__started_at__date__gte=since)
    result: dict[int, dict[date, Decimal]] = {}
    rows = sets.order_by("session__started_at").values_list(
        "exercise_id", "session__started_at", "weight_kg", "reps"
    )
    for exercise_id, started, weight, reps in rows:
        days = result.setdefault(exercise_id, {})
        day = timezone.localdate(started)
        days[day] = max(days.get(day, Decimal(0)), epley_1rm(weight, reps))
    return result


def _stalled(days: dict[date, Decimal], weeks: int) -> Decimal | None:
    """The old best that recent workouts did not beat, or None."""
    cutoff = timezone.localdate() - timedelta(weeks=weeks)
    recent = [value for day, value in days.items() if day > cutoff]
    older = [value for day, value in days.items() if day <= cutoff]
    if len(recent) < 2 or not older or max(recent) > max(older):
        return None
    return max(older)


def detect_plateau(member, exercise, weeks: int = 3) -> dict | None:
    """Tell when a lift has stalled: no higher estimated one-rep max for some weeks.

    Needs two workouts in that time and an earlier one to compare with. Returns None or
    {"exercise", "best", "weeks", "swap"}, where swap is another exercise to try that
    does not load an injured muscle.
    """
    from apps.assessments.services import muscles_to_avoid
    from apps.programs.services import loads

    days = _best_by_session(member, exercise).get(exercise.pk, {})
    best = _stalled(days, weeks)
    if best is None:
        return None
    avoid = muscles_to_avoid(member)
    options = exercise.alternatives()
    swap = next((option for option in options if not loads(option, avoid)), None)
    return {"exercise": exercise, "best": best, "weeks": weeks, "swap": swap}


def find_plateaus(member, weeks: int = 3, limit: int = 3) -> list[dict]:
    """Stalled lifts of a member, from the last six months of workouts."""
    from apps.exercises.models import Exercise

    since = timezone.localdate() - timedelta(days=182)
    stalled = [
        exercise_id
        for exercise_id, days in _best_by_session(member, since=since).items()
        if _stalled(days, weeks) is not None
    ][:limit]
    exercises = Exercise.objects.filter(pk__in=stalled).select_related("primary_muscle")
    found = (detect_plateau(member, exercise, weeks) for exercise in exercises)
    return [plateau for plateau in found if plateau]


def strength_history(member, exercise) -> list[dict]:
    """Best estimated one-rep max per training day, oldest first, for a chart."""
    days = _best_by_session(member, exercise).get(exercise.pk, {})
    return [
        {"date": day.isoformat(), "value": float(value)}
        for day, value in sorted(days.items())
    ]


def month_calendar(member, year: int, month: int) -> list[list[dict]]:
    """Weeks of one month, Monday first, with the finished workouts of each day."""
    sessions: dict[date, list[WorkoutSession]] = {}
    weeks = calendar.Calendar().monthdatescalendar(year, month)
    rows = member.workout_sessions.filter(
        ended_at__isnull=False,
        started_at__date__range=(weeks[0][0], weeks[-1][-1]),
    )
    for session in rows:
        day = timezone.localdate(session.started_at)
        sessions.setdefault(day, []).append(session)
    today = timezone.localdate()
    return [
        [
            {
                "date": day,
                "in_month": day.month == month,
                "is_today": day == today,
                "sessions": sessions.get(day, []),
            }
            for day in week
        ]
        for week in weeks
    ]


def with_totals(sessions: QuerySet) -> QuerySet:
    """Adds set_count and volume to a list of workouts, warm-ups left out."""
    working = (
        SetLog.objects.filter(session=OuterRef("pk"))
        .exclude(set_type=SetLog.SetType.WARM_UP)
        .order_by()
        .values("session")
    )
    return sessions.annotate(
        set_count=Subquery(working.annotate(n=Count("id")).values("n")),
        volume=Subquery(
            working.annotate(n=Sum(F("weight_kg") * F("reps"))).values("n")
        ),
    )


# --- Offline sync ---------------------------------------------------------------------


def sync_sets(member, rows: Iterable[dict]) -> dict:
    """Save sets a phone kept while it was offline.

    Each row has client_id, session, exercise, set_type, weight_kg, reps and rir or rpe.
    A client_id that is already saved counts as saved, so sending a batch twice does no
    harm. Returns {"saved": [client_id], "rejected": [{"client_id", "error"}],
    "records": number of records beaten}.
    """
    from .forms import SetLogForm, error_lines

    result: dict = {"saved": [], "rejected": [], "records": 0}
    finished: dict[int, WorkoutSession] = {}
    sessions = {
        str(session.pk): session
        for session in member.workout_sessions.select_related("member__user")
        if session.ended_at is None or timezone.now() - session.ended_at < SYNC_WINDOW
    }
    for row in list(rows)[:MAX_SYNC_ROWS]:
        client_id = str(row.get("client_id") or "") if isinstance(row, dict) else ""

        def reject(error, client_id=client_id):
            result["rejected"].append({"client_id": client_id, "error": error})

        if not client_id or len(client_id) > 40:
            reject("This set has no valid id.")
            continue
        known = SetLog.objects.filter(client_id=client_id).select_related("session")
        if saved := known.first():
            if saved.session.member_id == member.pk:
                result["saved"].append(client_id)
            else:
                reject("This set has no valid id.")
            continue
        session = sessions.get(str(row.get("session")))
        if session is None:
            reject("The workout is closed or not yours.")
            continue
        values = {key: str(value) for key, value in row.items() if value is not None}
        form = SetLogForm(values, user=member.user)
        if not form.is_valid():
            reject(" ".join(error_lines(form)))
            continue
        set_log = form.save(commit=False)
        set_log.session, set_log.client_id = session, client_id
        try:
            with transaction.atomic():
                records = log_set(set_log, form.cleaned_data["rest_seconds"])
        except IntegrityError:
            # Another tab sent the same set a moment ago.
            result["saved"].append(client_id)
            continue
        result["records"] += bool(records)
        result["saved"].append(client_id)
        if session.ended_at:
            finished[session.pk] = session
    for session in finished.values():
        WorkoutSession.objects.filter(pk=session.pk).update(
            effort_points=calculate_effort_points(session)
        )
    return result
