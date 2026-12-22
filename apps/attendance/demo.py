"""Demo data: eight weeks of visits that match the classes and PT sessions."""

from datetime import datetime, time, timedelta
from random import Random

from django.utils import timezone

from .models import CheckIn, OccupancySnapshot

DAYS = 56
HOURS = (6, 7, 8, 9, 12, 17, 18, 19, 20)
WEIGHTS = (4, 6, 4, 2, 1, 4, 7, 6, 3)
# Chance of a visit on a day without a class, per member of ctx.members.
HABITS = (0.1, 0.4, 0.35, 0.3, 0.45, 0.3, 0.25, 0.5)
WORKOUTS_PER_WEEK = (4, 2, 2, 2, 2, 2, 0, 0)


def _workout_days(per_week):
    """Days ago on which apps/workouts/demo.py logs a workout at 6 in the evening."""
    weeks = 8 if per_week == 4 else 4
    return {round(number * 7 / per_week) for number in range(1, weeks * per_week + 1)}


def _events(member):
    """Start and end of every class and PT session the member came to, per day."""
    events = {}
    lessons = member.class_bookings.filter(
        status="ATTENDED", session__studio__branch=member.branch
    ).values_list("session__starts_at", "session__ends_at")
    sessions = member.pt_sessions.filter(
        status="COMPLETED", branch=member.branch
    ).values_list("starts_at", "ends_at")
    for start, end in [*lessons, *sessions]:
        events.setdefault(timezone.localdate(start), []).append((start, end))
    return events


def _covered_days(member, first):
    """Days since first on which a membership let the member in."""
    days, yesterday = set(), timezone.localdate() - timedelta(days=1)
    for subscription in member.subscriptions.exclude(status="PENDING"):
        last = min(subscription.end_date, yesterday)
        if subscription.frozen_from:
            last = min(last, subscription.frozen_from - timedelta(days=1))
        day = max(subscription.start_date, first)
        while day <= last:
            days.add(day)
            day += timedelta(days=1)
    return days


def _add_visits(member, rng, chance, per_week):
    today = timezone.localdate()
    events = _events(member)
    covered = _covered_days(member, today - timedelta(days=DAYS))
    trained = {today - timedelta(days=back) for back in _workout_days(per_week)}
    if per_week == 4:  # The demo member came on each of the last four days.
        covered_streak = {today - timedelta(days=back) for back in range(1, 5)}
    else:
        covered_streak = set()
    visits = []
    for day in sorted(covered | set(events)):
        spans = list(events.get(day, []))
        if day in trained & covered:
            start = timezone.make_aware(datetime.combine(day, time(18, 5)))
            spans.append((start, start + timedelta(minutes=105)))
        elif not spans and (day in covered_streak or rng.random() < chance):
            hour = rng.choices(HOURS, WEIGHTS)[0]
            start = timezone.make_aware(
                datetime.combine(day, time(hour, rng.randrange(20, 60)))
            )
            spans.append((start, start + timedelta(minutes=rng.randint(40, 90))))
        for start, end in _merge(spans):
            visits.append(
                CheckIn(
                    member=member,
                    branch=member.branch,
                    method=rng.choices(["QR", "PIN", "MANUAL"], [7, 2, 1])[0],
                    checked_in_at=start - timedelta(minutes=rng.randint(5, 12)),
                    checked_out_at=end + timedelta(minutes=rng.randint(5, 12)),
                )
            )
    CheckIn.objects.bulk_create(visits)


def _merge(spans):
    """One visit for things that follow each other within 90 minutes."""
    merged = []
    for start, end in sorted(spans):
        if merged and start - merged[-1][1] <= timedelta(minutes=90):
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _add_snapshots(branch):
    """What auto_checkout would have stored today, one an hour."""
    now = timezone.now()
    moment = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    if branch.snapshots.filter(taken_at__gte=moment).exists():
        return
    rows = []
    while moment < now:
        inside = branch.checkins.filter(checked_in_at__lte=moment).exclude(
            checked_out_at__lte=moment
        )
        rows.append(
            OccupancySnapshot(branch=branch, taken_at=moment, count=inside.count())
        )
        moment += timedelta(hours=1)
    OccupancySnapshot.objects.bulk_create(rows)


def load(ctx):
    rng = Random(7)
    if not CheckIn.objects.filter(member__in=ctx.members).exists():
        for member, chance, per_week in zip(
            ctx.members, HABITS, WORKOUTS_PER_WEEK, strict=True
        ):
            _add_visits(member, rng, chance, per_week)
        for number, minutes in ((1, 48), (3, 25), (4, 35)):
            member = ctx.members[number]
            CheckIn.objects.create(
                member=member,
                branch=member.branch,
                method="QR",
                checked_in_at=timezone.now() - timedelta(minutes=minutes),
            )
    for branch in ctx.branches:
        _add_snapshots(branch)
