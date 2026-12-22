"""Demo data: tests, posture checks, injuries and a rehab plan for the demo clients."""

from datetime import timedelta

from django.utils import timezone

from apps.exercises.models import Exercise, MuscleGroup

from .models import (
    FitnessAssessment,
    InjuryRecord,
    PainCheckIn,
    PostureAssessment,
    RehabExercise,
    RehabPlan,
)
from .services import save_posture_check

# days ago, resting heart rate, blood pressure, push-ups, plank, reach, notes
TESTS = [
    (86, 76, "126/82", 14, 45, 2, "First test. Work on the plank and hamstrings."),
    (43, 72, "122/80", 20, 65, 5, "Steady gains. Push-ups are clean to the floor."),
    (2, 68, "120/78", 26, 85, 8, "Good progress in all four parts."),
]
# days ago, head, shoulders, pelvis, knees
POSTURE = [(60, 21.5, 6.2, 7.8, 4.1), (4, 16.4, 4.0, 5.2, 3.6)]
# weeks after the start, pain, note
PAIN = [(1, 4, "Sore after overhead work"), (2, 3, ""), (3, 2, "Fine in daily life")]


def rehab_exercises() -> list[Exercise]:
    """Easy library moves for the upper back, then whatever else is for beginners."""
    easy = Exercise.objects.filter(is_custom=False, difficulty="BEGINNER")
    back = list(easy.filter(primary_muscle__slug__in=["upper-back", "lats"])[:2])
    core = list(easy.filter(primary_muscle__slug="core")[:1])
    return back + core or list(easy[:3])


def load(ctx):
    member, trainer = ctx.members[0], ctx.trainers[0]
    today = timezone.localdate()

    if not member.fitness_assessments.exists():
        for back, pulse, pressure, pushups, plank, reach, notes in TESTS:
            FitnessAssessment.objects.create(
                member=member,
                assessor=trainer,
                date=today - timedelta(days=back),
                resting_hr=pulse,
                blood_pressure=pressure,
                pushups=pushups,
                plank_seconds=plank,
                sit_reach_cm=reach,
                notes=notes,
            )
    if not member.posture_assessments.exists():
        for back, head, shoulders, pelvis, knees in POSTURE:
            save_posture_check(
                PostureAssessment(
                    member=member,
                    assessor=trainer,
                    method=PostureAssessment.Method.TRAINER,
                    date=today - timedelta(days=back),
                    head_forward_deg=head,
                    shoulder_tilt_deg=shoulders,
                    pelvic_tilt_deg=pelvis,
                    knee_valgus_deg=knees,
                )
            )

    muscles = {muscle.slug: muscle for muscle in MuscleGroup.objects.all()}
    if "shoulders" not in muscles or member.injuries.exists():
        return
    if "calves" in muscles:
        InjuryRecord.objects.create(
            member=member,
            muscle_group=muscles["calves"],
            description="Pulled it on the stairs",
            pain_level=5,
            started_on=today - timedelta(days=120),
            is_active=False,
            cleared_by=trainer.user,
        )
    started = today - timedelta(days=24)
    injury = InjuryRecord.objects.create(
        member=member,
        muscle_group=muscles["shoulders"],
        description="Front of the right shoulder hurts when I press overhead",
        pain_level=5,
        started_on=started,
    )
    PainCheckIn.objects.bulk_create(
        PainCheckIn(
            member=member,
            injury=injury,
            date=started + timedelta(weeks=week),
            pain_level=pain,
            notes=note,
        )
        for week, pain, note in PAIN
    )
    plan = RehabPlan.objects.create(
        member=member,
        injury=injury,
        created_by=trainer.user,
        start_date=started + timedelta(days=2),
        weeks=6,
        notes="Move slowly and stay below pain 3 of 10. No overhead pressing for now.",
    )
    RehabExercise.objects.bulk_create(
        RehabExercise(
            plan=plan, exercise=exercise, sets=2, reps="12", times_per_week=3, order=n
        )
        for n, exercise in enumerate(rehab_exercises(), start=1)
    )
