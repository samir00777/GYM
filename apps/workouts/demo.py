"""Demo data: finished workouts with sets and records."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from random import Random

from django.utils import timezone

from apps.exercises.models import Exercise

from .models import RestTimerPreset, SetLog, WorkoutSession
from .services import finish_workout, log_set

# Exercise, start weight in kg (scaled per member), weekly gain in kg, reps, sets.
# The overhead press gains nothing, so the plateau detector has something to find.
ROUTINE = {
    "Upper A": [
        ("barbell-bench-press", 60, 1.25, 8, 4),
        ("chest-supported-dumbbell-row", 18, 0.5, 11, 3),
        ("seated-dumbbell-press", 14, 0.5, 11, 3),
        ("cable-triceps-pushdown", 20, 0.5, 13, 3),
    ],
    "Lower A": [
        ("back-squat", 80, 2, 6, 4),
        ("romanian-deadlift", 65, 1.5, 9, 3),
        ("walking-lunge", 12, 0.5, 12, 3),
        ("plank", 0, 0, 1, 3),
    ],
    "Upper B": [
        ("overhead-press", 40, 0, 7, 4),
        ("lat-pulldown", 50, 1, 11, 3),
        ("incline-dumbbell-press", 20, 0.5, 11, 3),
        ("barbell-curl", 25, 0.5, 11, 3),
    ],
    "Lower B": [
        ("conventional-deadlift", 100, 2.5, 5, 3),
        ("hip-thrust", 70, 2, 12, 3),
        ("lying-leg-curl", 35, 0.5, 11, 3),
        ("dead-bug", 0, 0, 10, 3),
    ],
}
NOTES = ["", "", "", "Slept well, felt strong.", "Short on time today."]


def _finish(session, minutes, rng):
    """Close a workout in the past, as if it had been logged on that day."""
    session.mood = rng.choice(WorkoutSession.Mood.values)
    session.notes = rng.choice(NOTES)
    finish_workout(session)
    session.ended_at = session.started_at + timedelta(minutes=minutes)
    WorkoutSession.objects.filter(pk=session.pk).update(ended_at=session.ended_at)


def _add_workouts(member, exercises, rng, *, weeks, per_week, scale):
    today = timezone.localdate()
    enrollment = member.enrollments.filter(is_active=True).first()
    titles = list(ROUTINE)
    count = weeks * per_week
    for number in range(count):
        day = today - timedelta(days=round((count - number) * 7 / per_week))
        title = titles[number % len(titles)]
        week = number // per_week
        program_day = None
        if enrollment and day >= enrollment.start_date:
            program_day = (
                enrollment.program.weeks.get(
                    week_number=(day - enrollment.start_date).days // 7 + 1
                )
                .days.filter(title=title)
                .first()
            )
        started = datetime.combine(day, time(18, rng.choice([5, 20, 40])))
        session = WorkoutSession.objects.create(
            member=member,
            title=title,
            program_day=program_day,
            started_at=timezone.make_aware(started),
        )
        for slug, start, gain, reps, sets in ROUTINE[title]:
            weight = Decimal(str(round((start * scale + gain * week) * 2) / 2))
            if not start:
                weight = Decimal(0)
            for index in range(sets):
                log_set(
                    SetLog(
                        session=session,
                        exercise=exercises[slug],
                        weight_kg=weight,
                        reps=max(1, reps - (1 if index == sets - 1 else 0)),
                        rir=None if not start else max(1, 3 - index),
                    )
                )
        _finish(session, rng.randint(48, 75), rng)


def load(ctx):
    rng = Random(7)
    exercises = {
        exercise.slug: exercise for exercise in Exercise.objects.filter(is_custom=False)
    }
    for number, member in enumerate(ctx.members):
        if member.workout_sessions.exists():
            continue
        if number == 0:
            _add_workouts(member, exercises, rng, weeks=8, per_week=4, scale=0.725)
            RestTimerPreset.objects.get_or_create(
                member=member,
                exercise=exercises["back-squat"],
                defaults={"seconds": 180},
            )
        elif number < 6:
            scale = rng.choice([0.5, 0.6, 0.75, 0.9])
            _add_workouts(member, exercises, rng, weeks=4, per_week=2, scale=scale)
