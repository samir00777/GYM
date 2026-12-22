"""Demo data: the exercise library and two custom exercises."""

from .models import Equipment, Exercise, MuscleGroup
from .services import load_library

CUSTOM = [
    {
        "slug": "tempo-goblet-squat",
        "name": "Tempo goblet squat",
        "muscle": "quads",
        "helpers": ["glutes"],
        "equipment": ["dumbbells"],
        "instructions": "Hold a dumbbell against your chest.\n"
        "Take four seconds to squat down.\n"
        "Pause for one second at the bottom.\n"
        "Stand up at normal speed.",
        "tips": "Count out loud. It keeps the tempo honest.",
    },
    {
        "slug": "office-desk-row",
        "name": "Office desk row",
        "muscle": "upper-back",
        "helpers": ["lats", "biceps"],
        "equipment": ["bodyweight"],
        "instructions": "Hold the edge of a heavy, fixed desk and lean back.\n"
        "Pull your chest towards the edge.\n"
        "Lower yourself slowly until your arms are straight.",
        "tips": "Check that the desk cannot tip before you start.",
    },
]


def load(ctx):
    load_library()
    authors = [ctx.trainers[0].user, ctx.members[0].user]
    for author, row in zip(authors, CUSTOM, strict=True):
        exercise, created = Exercise.objects.get_or_create(
            slug=row["slug"],
            defaults={
                "name": row["name"],
                "primary_muscle": MuscleGroup.objects.get(slug=row["muscle"]),
                "instructions": row["instructions"],
                "tips": row["tips"],
                "is_custom": True,
                "created_by": author,
            },
        )
        if created:
            exercise.synergists.set(MuscleGroup.objects.filter(slug__in=row["helpers"]))
            exercise.equipment.set(Equipment.objects.filter(slug__in=row["equipment"]))
