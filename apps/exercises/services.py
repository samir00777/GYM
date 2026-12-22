"""Exercise library: business logic."""

import json
from pathlib import Path

from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.utils.text import slugify

from apps.core.utils import generate_unique_slug

from .models import Equipment, Exercise, MuscleGroup

LIBRARY_FILE = Path(__file__).resolve().parent / "fixtures" / "exercise_library.json"

# Words that are already pages under /exercises/, so no exercise may use them.
RESERVED_SLUGS = ("new", "body-map")


def visible_exercises(user=None) -> QuerySet:
    """The library, plus the custom exercises this person may see.

    Custom exercises are private to their author, with two exceptions: anything used in
    a published program is public, and a coach and their active clients see each other's.
    """
    from apps.programs.models import ProgramExercise

    published = ProgramExercise.objects.filter(day__week__program__is_published=True)
    allowed = Q(is_custom=False) | Q(pk__in=published.values("exercise"))
    if user is not None and user.is_authenticated:
        allowed |= Q(created_by=user)
        if user.is_member():
            member = user.member_profile
            coaches = member.trainer_assignments.filter(is_active=True)
            own_programs = ProgramExercise.objects.filter(
                day__week__program__enrollments__member=member
            )
            allowed |= Q(created_by__in=coaches.values("trainer__user"))
            allowed |= Q(pk__in=own_programs.values("exercise"))
        elif user.is_trainer():
            clients = user.trainer_profile.client_assignments.filter(is_active=True)
            allowed |= Q(created_by__in=clients.values("member__user"))
        elif user.role == "ADMIN":
            allowed = Q()
    return Exercise.objects.filter(allowed).select_related("primary_muscle")


def new_exercise_slug(name: str) -> str:
    """Free slug for an exercise that does not hide one of the library pages."""
    text = f"{name} exercise" if slugify(name) in RESERVED_SLUGS else name
    return generate_unique_slug(Exercise, text)


def muscles_with_counts() -> QuerySet:
    """Every muscle group with the number of library exercises that train it most."""
    return MuscleGroup.objects.annotate(
        exercise_count=Count("exercises", filter=Q(exercises__is_custom=False))
    )


def exercise_choices(user=None) -> list[tuple[str, list[tuple[int, str]]]]:
    """Visible exercises grouped by main muscle, ready for a <select>."""
    groups: dict[str, list[tuple[int, str]]] = {}
    rows = visible_exercises(user).order_by("primary_muscle__name", "name")
    for pk, name, muscle in rows.values_list("pk", "name", "primary_muscle__name"):
        groups.setdefault(muscle, []).append((pk, name))
    return list(groups.items())


def muscle_role_levels(exercise: Exercise) -> dict[str, int]:
    """Body map levels for one exercise: 4 main muscle, 2 helpers, 1 stabilisers."""
    levels = {muscle.slug: 1 for muscle in exercise.stabilizers.all()}
    levels.update({muscle.slug: 2 for muscle in exercise.synergists.all()})
    levels[exercise.primary_muscle.slug] = 4
    return levels


@transaction.atomic
def load_library(path: Path = LIBRARY_FILE, *, update: bool = False) -> dict[str, int]:
    """Load muscles, equipment and exercises from a JSON file.

    Safe to run again: what exists is left as it is. With update=True the text and
    muscle roles of library exercises are refreshed; videos and pictures are kept.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    muscles = {
        row["slug"]: MuscleGroup.objects.get_or_create(
            slug=row["slug"],
            defaults={
                "name": row["name"],
                "body_region": row["body_region"],
                "svg_id": row["slug"],
            },
        )[0]
        for row in data["muscles"]
    }
    equipment = {
        row["slug"]: Equipment.objects.get_or_create(
            slug=row["slug"], defaults={"name": row["name"]}
        )[0]
        for row in data["equipment"]
    }
    known = {
        exercise.name.lower(): exercise
        for exercise in Exercise.objects.filter(is_custom=False)
    }
    result = {"created": 0, "updated": 0, "unchanged": 0}
    for row in data["exercises"]:
        exercise = known.get(row["name"].lower())
        if exercise and not update:
            result["unchanged"] += 1
            continue
        result["updated" if exercise else "created"] += 1
        exercise = exercise or Exercise(
            name=row["name"], slug=generate_unique_slug(Exercise, row["slug"])
        )
        exercise.primary_muscle = muscles[row["primary"]]
        for field in ("mechanics", "force", "difficulty"):
            setattr(exercise, field, row[field])
        for field in ("instructions", "tips", "common_mistakes"):
            setattr(exercise, field, "\n".join(row[field]))
        exercise.save()
        exercise.synergists.set(muscles[slug] for slug in row["synergists"])
        exercise.stabilizers.set(muscles[slug] for slug in row["stabilizers"])
        exercise.equipment.set(equipment[slug] for slug in row["equipment"])
    return result
