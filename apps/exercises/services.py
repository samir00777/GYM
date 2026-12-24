"""Exercise library: business logic."""

import json
from pathlib import Path

from django.db import transaction
from django.db.models import Count, Prefetch, Q, QuerySet
from django.utils.text import slugify

from apps.core.utils import generate_unique_slug

from .models import Equipment, Exercise, Muscle, MuscleGroup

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
    """Every muscle group and its single muscles (group.muscles.all), each with the
    number of library exercises that train it most."""
    in_library = Count("exercises", filter=Q(exercises__is_custom=False))
    single = Muscle.objects.annotate(exercise_count=in_library)
    return MuscleGroup.objects.annotate(exercise_count=in_library).prefetch_related(
        Prefetch("muscles", single)
    )


def muscle_choices() -> list:
    """Groups and their single muscles by slug, ready for a grouped <select>."""
    choices = [("", "Any muscle")]
    for group in MuscleGroup.objects.prefetch_related("muscles"):
        rows = [(muscle.slug, muscle.name) for muscle in group.muscles.all()]
        choices.append((group.name, [(group.slug, f"{group.name}, all"), *rows]))
    return choices


def trained_by(slug: str) -> tuple[Q, Q]:
    """Filters for the exercises that train a muscle or a group: (most, as a helper)."""
    if MuscleGroup.objects.filter(slug=slug).exists():
        return Q(primary_muscle__slug=slug), Q(synergists__slug=slug)
    return Q(targets__slug=slug), Q(assists__slug=slug)


def exercise_choices(user=None) -> list[tuple[str, list[tuple[int, str]]]]:
    """Visible exercises grouped by main muscle, ready for a <select>."""
    groups: dict[str, list[tuple[int, str]]] = {}
    rows = visible_exercises(user).order_by("primary_muscle__name", "name")
    for pk, name, muscle in rows.values_list("pk", "name", "primary_muscle__name"):
        groups.setdefault(muscle, []).append((pk, name))
    return list(groups.items())


def muscles_by_group() -> dict[int, list[str]]:
    """{group id: slugs of its single muscles}."""
    groups: dict[int, list[str]] = {}
    for slug, group in Muscle.objects.values_list("slug", "group_id"):
        groups.setdefault(group, []).append(slug)
    return groups


def muscles_worked(exercise: Exercise, by_group: dict[int, list[str]]) -> dict:
    """{muscle slug: 4 when it does most of the work, 2 when it helps}.

    An exercise without exact muscles, such as one a member added, counts for every
    muscle of its groups.
    """
    targets = [muscle.slug for muscle in exercise.targets.all()]
    if targets:
        helpers = [muscle.slug for muscle in exercise.assists.all()]
    else:
        targets = by_group.get(exercise.primary_muscle_id, [])
        helpers = [
            slug
            for group in exercise.synergists.all()
            for slug in by_group.get(group.pk, [])
        ]
    return dict.fromkeys(helpers, 2) | dict.fromkeys(targets, 4)


def muscle_role_levels(exercise: Exercise) -> dict[str, int]:
    """Body map levels for one exercise: 4 main muscles, 2 helpers, 1 stabilisers."""
    by_group = muscles_by_group()
    steady = {
        slug: 1
        for group in exercise.stabilizers.all()
        for slug in by_group.get(group.pk, [])
    }
    return steady | muscles_worked(exercise, by_group)


def _set_muscles(exercise: Exercise, row: dict, groups: dict, single: dict) -> None:
    exercise.synergists.set(groups[slug] for slug in row["synergists"])
    exercise.stabilizers.set(groups[slug] for slug in row["stabilizers"])
    exercise.targets.set(single[slug] for slug in row.get("targets", []))
    exercise.assists.set(single[slug] for slug in row.get("assists", []))


@transaction.atomic
def load_library(path: Path = LIBRARY_FILE, *, update: bool = False) -> dict[str, int]:
    """Load muscles, equipment and exercises from a JSON file.

    Safe to run again: what exists is left as it is, but an exercise that has no exact
    muscles yet gets its muscle roles. With update=True the text and muscle roles of
    library exercises are refreshed; videos and pictures are kept.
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
    parts = {}
    for order, row in enumerate(data.get("parts", [])):
        fields = {key: row[key] for key in ("name", "latin", "layer", "action")}
        fields |= {"group": muscles[row["group"]], "order": order}
        save = (
            Muscle.objects.update_or_create if update else Muscle.objects.get_or_create
        )
        parts[row["slug"]] = save(slug=row["slug"], defaults=fields)[0]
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
    exact = set(
        Exercise.objects.filter(targets__isnull=False).values_list("pk", flat=True)
    )
    result = {"created": 0, "updated": 0, "unchanged": 0}
    for row in data["exercises"]:
        exercise = known.get(row["name"].lower())
        if exercise and not update:
            if exercise.pk in exact or not row.get("targets"):
                result["unchanged"] += 1
                continue
            result["updated"] += 1
            exercise.primary_muscle = muscles[row["primary"]]
            exercise.save(update_fields=["primary_muscle", "updated_at"])
            _set_muscles(exercise, row, muscles, parts)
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
        _set_muscles(exercise, row, muscles, parts)
        exercise.equipment.set(equipment[slug] for slug in row["equipment"])
    return result
