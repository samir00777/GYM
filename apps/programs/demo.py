"""Demo data: programs, enrolments and daily workouts with scores."""

from datetime import timedelta
from decimal import Decimal
from random import Random

from django.utils import timezone

from apps.exercises.models import Exercise

from .models import DailyWorkout, Program, ProgramCategory, WODScore
from .services import enroll_member, generate_program, save_program_plan

# A line is: exercise, sets, reps, RIR, rest, easier exercise, note.
UPPER_A = (
    "Upper A",
    "Chest and upper back first.",
    [
        ("barbell-bench-press", 4, "6-8", 2, 150, "machine-chest-press", ""),
        ("pull-up", 4, "6-10", 2, 150, "lat-pulldown", "Add weight above 10 reps"),
        ("seated-dumbbell-press", 3, "10-12", 2, 90, None, ""),
        ("chest-supported-dumbbell-row", 3, "10-12", 2, 90, None, ""),
        ("cable-triceps-pushdown", 3, "12-15", 1, 60, None, ""),
    ],
)
LOWER_A = (
    "Lower A",
    "Squat first, then the hinge.",
    [
        ("back-squat", 4, "5-8", 2, 180, "goblet-squat", ""),
        ("romanian-deadlift", 3, "8-10", 2, 120, "dumbbell-romanian-deadlift", ""),
        ("walking-lunge", 3, "12 a leg", 3, 90, "bodyweight-squat", ""),
        ("standing-calf-raise", 3, "12-15", 1, 60, None, ""),
        ("plank", 3, "45s", None, 60, None, ""),
    ],
)
UPPER_B = (
    "Upper B",
    "Shoulders and arms.",
    [
        ("overhead-press", 4, "6-8", 2, 150, "standing-dumbbell-press", ""),
        ("lat-pulldown", 3, "10-12", 2, 90, None, ""),
        ("incline-dumbbell-press", 3, "10-12", 2, 90, None, ""),
        ("dumbbell-lateral-raise", 3, "12-15", 1, 60, None, ""),
        ("barbell-curl", 3, "10-12", 1, 60, None, ""),
    ],
)
LOWER_B = (
    "Lower B",
    "Hinge first, then one leg at a time.",
    [
        ("conventional-deadlift", 3, "5", 3, 180, "dumbbell-romanian-deadlift", ""),
        ("front-squat", 3, "8", 2, 150, "goblet-squat", ""),
        ("hip-thrust", 3, "12", 2, 90, "glute-bridge", ""),
        ("lying-leg-curl", 3, "10-12", 1, 75, None, ""),
        ("dead-bug", 3, "30s", None, 45, None, ""),
    ],
)

PROGRAMS = [
    {
        "slug": "hypertrophy-foundation",
        "title": "Hypertrophy foundation",
        "category": "Muscle building",
        "goal": "BUILD_MUSCLE",
        "level": "INTERMEDIATE",
        "minutes": 70,
        "equipment": "FULL_GYM",
        "summary": "An upper and lower split, four days a week. Every working set has a "
        "target RIR, so you know how hard to push. Week 5 is lighter.",
        "weeks": [
            ("Find your weights", False),
            ("Add a rep where you can", False),
            ("Add a little weight", False),
            ("Push hard", False),
            ("Recover", True),
            ("Start again, a bit heavier", False),
            ("Add a little weight", False),
            ("Best week", False),
        ],
        "days": [UPPER_A, LOWER_A, UPPER_B, LOWER_B],
    },
    {
        "slug": "fat-loss-engine",
        "title": "Fat-loss engine",
        "category": "Fat loss",
        "goal": "LOSE_FAT",
        "level": "BEGINNER",
        "minutes": 45,
        "equipment": "DUMBBELLS",
        "summary": "Three full-body dumbbell days a week with short rests. Easier options "
        "are listed for sore knees. Eat to your calorie target alongside it.",
        "weeks": [
            ("Learn the moves", False),
            ("Same weight, more reps", False),
            ("Heavier dumbbells", False),
            ("Recover", True),
            ("Shorter rests", False),
            ("Best week", False),
        ],
        "days": [
            (
                "Full body A",
                "",
                [
                    ("goblet-squat", 3, "12", 3, 60, "sit-to-stand", ""),
                    ("dumbbell-floor-press", 3, "12", 3, 60, "incline-push-up", ""),
                    ("one-arm-dumbbell-row", 3, "12 an arm", 3, 45, None, ""),
                    ("side-plank", 2, "30s a side", None, 45, None, ""),
                ],
            ),
            (
                "Full body B",
                "",
                [
                    ("dumbbell-romanian-deadlift", 3, "12", 3, 60, "glute-bridge", ""),
                    ("standing-dumbbell-press", 3, "10", 3, 60, None, ""),
                    ("farmer-carry", 4, "40s", None, 60, None, "Stand tall"),
                    ("dead-bug", 3, "30s", None, 30, None, ""),
                ],
            ),
            (
                "Conditioning",
                "Keep moving, but keep your form.",
                [
                    ("walking-lunge", 3, "10 a leg", 3, 60, "sit-to-stand", ""),
                    ("push-up", 3, "8-12", 2, 60, "incline-push-up", ""),
                    ("mountain-climber", 4, "30s", None, 45, None, ""),
                    ("dumbbell-reverse-fly", 3, "15", 2, 45, None, ""),
                ],
            ),
        ],
    },
    {
        "slug": "strength-peak",
        "title": "Strength peak",
        "category": "Strength",
        "goal": "GAIN_STRENGTH",
        "level": "ADVANCED",
        "minutes": 90,
        "equipment": "FULL_GYM",
        "premium": True,
        "summary": "Twelve weeks around the squat, bench press, deadlift and overhead "
        "press. Every fourth week is a deload.",
        "weeks": [
            ("Volume", False),
            ("Volume", False),
            ("Volume, heavier", False),
            ("Recover", True),
            ("Strength", False),
            ("Strength", False),
            ("Strength, heavier", False),
            ("Recover", True),
            ("Peak", False),
            ("Peak", False),
            ("Peak, heaviest", False),
            ("Recover and retest", True),
        ],
        "days": [
            (
                "Squat and bench",
                "",
                [
                    ("back-squat", 5, "5", 2, 240, None, ""),
                    ("barbell-bench-press", 5, "5", 2, 240, None, ""),
                    ("barbell-row", 3, "8", 2, 120, None, ""),
                ],
            ),
            (
                "Deadlift and press",
                "",
                [
                    ("conventional-deadlift", 4, "4", 2, 240, None, ""),
                    ("overhead-press", 4, "6", 2, 150, None, ""),
                    ("weighted-pull-up", 3, "6", 2, 150, "pull-up", ""),
                ],
            ),
            (
                "Upper volume",
                "",
                [
                    ("close-grip-bench-press", 4, "8", 2, 120, None, ""),
                    ("barbell-row", 4, "8", 2, 120, None, ""),
                    ("face-pull", 3, "15", 2, 60, None, ""),
                ],
            ),
            (
                "Lower volume",
                "",
                [
                    (
                        "back-squat",
                        4,
                        "6",
                        2,
                        180,
                        None,
                        "Pause 2 seconds at the bottom",
                    ),
                    ("good-morning", 3, "10", 3, 120, "back-extension", ""),
                    ("bulgarian-split-squat", 3, "8 a leg", 2, 90, None, ""),
                ],
            ),
        ],
    },
    {
        "slug": "home-bodyweight",
        "title": "Home bodyweight",
        "category": "Home training",
        "goal": "GET_FIT",
        "level": "BEGINNER",
        "minutes": 35,
        "equipment": "BODYWEIGHT",
        "summary": "No equipment needed. Push-ups, squats and planks that get a little "
        "harder each week. A good first program.",
        "weeks": [
            ("Learn the moves", False),
            ("One more rep each set", False),
            ("Slower on the way down", False),
            ("Best week", False),
        ],
        "days": [
            (
                "Push and core",
                "",
                [
                    ("push-up", 4, "6-12", 2, 90, "incline-push-up", ""),
                    ("wall-slide", 3, "10", 3, 45, None, ""),
                    ("plank", 3, "30-45s", None, 60, None, ""),
                ],
            ),
            (
                "Legs",
                "",
                [
                    ("bodyweight-squat", 4, "15-20", 3, 60, "sit-to-stand", ""),
                    ("glute-bridge", 3, "15", 3, 60, None, ""),
                    ("standing-calf-raise", 3, "15", 2, 45, None, ""),
                ],
            ),
            (
                "Full body",
                "",
                [
                    ("burpee", 5, "8", 3, 90, "mountain-climber", ""),
                    ("prone-y-raise", 3, "12", 2, 45, None, ""),
                    ("bird-dog", 3, "30s a side", None, 45, None, ""),
                ],
            ),
        ],
    },
    {
        "slug": "glute-and-leg-focus",
        "title": "Glute and leg focus",
        "category": "Muscle building",
        "goal": "BUILD_MUSCLE",
        "level": "BEGINNER",
        "minutes": 55,
        "equipment": "HOME",
        "gender": "WOMEN",
        "summary": "Two lower-body days and one upper-body day a week, with a barbell, "
        "dumbbells and a band.",
        "weeks": [
            ("Find your weights", False),
            ("Add a rep where you can", False),
            ("Add a little weight", False),
            ("Recover", True),
            ("Heavier again", False),
            ("Best week", False),
        ],
        "days": [
            (
                "Glutes",
                "",
                [
                    ("banded-lateral-walk", 2, "15 a side", 3, 45, None, "Warm-up"),
                    ("hip-thrust", 4, "8-12", 2, 120, "glute-bridge", ""),
                    ("dumbbell-step-up", 3, "10 a leg", 2, 90, None, ""),
                    ("clamshell", 3, "15 a side", 2, 45, None, ""),
                ],
            ),
            (
                "Upper body",
                "",
                [
                    ("incline-dumbbell-press", 3, "10-12", 2, 90, None, ""),
                    ("band-lat-pulldown", 3, "12", 2, 75, None, ""),
                    ("dumbbell-lateral-raise", 3, "12-15", 2, 60, None, ""),
                    ("band-pull-apart", 3, "15", 3, 45, None, ""),
                ],
            ),
            (
                "Legs",
                "",
                [
                    ("goblet-squat", 4, "10-12", 2, 90, "bodyweight-squat", ""),
                    ("dumbbell-romanian-deadlift", 3, "10", 2, 90, None, ""),
                    ("bulgarian-split-squat", 3, "8 a leg", 2, 90, "wall-sit", ""),
                    ("dumbbell-calf-raise", 3, "15", 1, 45, None, ""),
                ],
            ),
        ],
    },
]

DRAFT = {
    "slug": "desk-back-reset",
    "title": "Desk back reset",
    "category": "Home training",
    "goal": "GET_FIT",
    "level": "BEGINNER",
    "minutes": 20,
    "equipment": "BODYWEIGHT",
    "summary": "Two short sessions a week for people who sit all day.",
    "weeks": [("Learn the moves", False), ("Hold a little longer", False)],
    "days": [
        (
            "Upper back",
            "",
            [
                ("chin-tuck", 3, "5 x 5s", None, 30, None, ""),
                ("wall-slide", 3, "10", 3, 45, None, ""),
                ("prone-y-raise", 3, "10", 3, 45, None, ""),
            ],
        ),
        (
            "Hips and lower back",
            "",
            [
                ("half-kneeling-hip-flexor-stretch", 2, "30s", None, 30, None, ""),
                ("glute-bridge", 3, "12", 3, 45, None, ""),
                ("bird-dog", 3, "30s", None, 45, None, ""),
            ],
        ),
    ],
}

# Title, Rx, scaled, minutes, score type. They repeat in this order.
DAILY = [
    (
        "Thruster ladder",
        "21, 15 and 9 reps of:\nThrusters, 40 kg\nPull-ups",
        "21, 15 and 9 reps of:\nThrusters, 20 kg\nBand lat pulldowns",
        20,
        "TIME",
    ),
    (
        "Bodyweight rounds",
        "As many reps as you can in 12 minutes:\n5 pull-ups\n10 push-ups\n15 squats",
        "As many reps as you can in 12 minutes:\n5 band lat pulldowns\n"
        "10 incline push-ups\n15 squats to a chair",
        12,
        "REPS",
    ),
    (
        "Heavy front squat",
        "Build to your best set of 3 front squats in 20 minutes.",
        "Build to your best set of 5 goblet squats in 20 minutes.",
        20,
        "WEIGHT",
    ),
    (
        "Swing and burpee",
        "5 rounds for time:\n20 kettlebell swings, 24 kg\n10 burpees",
        "4 rounds for time:\n15 kettlebell swings, 12 kg\n8 burpees without the jump",
        18,
        "TIME",
    ),
    (
        "Carry and climb",
        "As many reps as you can in 10 minutes:\n40 m farmer carry, counts as 10\n"
        "20 mountain climbers",
        "The same with lighter dumbbells and slow mountain climbers.",
        10,
        "REPS",
    ),
]
SCORES = {"TIME": (480, 1000), "REPS": (110, 260), "WEIGHT": (40, 110)}


def _plan(row, library):
    names = ("sets", "reps", "target_rir", "rest_seconds")
    days = [
        {
            "title": title,
            "notes": notes,
            "exercises": [
                {
                    "exercise": library[slug],
                    **dict(zip(names, (sets, reps, rir, rest), strict=True)),
                    "scaled_alternative": library.get(easier),
                    "tempo": "",
                    "notes": note,
                }
                for slug, sets, reps, rir, rest, easier, note in lines
            ],
        }
        for title, notes, lines in row["days"]
    ]
    return [
        {"focus": focus, "is_deload": deload, "days": days if number == 0 else None}
        for number, (focus, deload) in enumerate(row["weeks"])
    ]


def _add_program(row, author, library, published=True):
    category, _ = ProgramCategory.objects.get_or_create(
        slug=row["category"].lower().replace(" ", "-"),
        defaults={"name": row["category"]},
    )
    program, created = Program.objects.get_or_create(
        slug=row["slug"],
        defaults={
            "title": row["title"],
            "category": category,
            "goal": row["goal"],
            "level": row["level"],
            "days_per_week": len(row["days"]),
            "duration_weeks": len(row["weeks"]),
            "minutes_per_session": row["minutes"],
            "equipment": row["equipment"],
            "gender_focus": row.get("gender", "ALL"),
            "author": author,
            "summary": row["summary"],
            "is_premium": row.get("premium", False),
            "is_published": published,
        },
    )
    if created:
        save_program_plan(program, _plan(row, library))
    return program


def load(ctx):
    rng = Random(7)
    today = timezone.localdate()
    library = {
        exercise.slug: exercise for exercise in Exercise.objects.filter(is_custom=False)
    }
    programs = [
        _add_program(row, ctx.trainers[number % len(ctx.trainers)].user, library)
        for number, row in enumerate(PROGRAMS)
    ]
    _add_program(DRAFT, ctx.trainers[0].user, library, published=False)

    for number, member in enumerate(ctx.members[:6]):
        if member.enrollments.exists():
            continue
        # The demo member is in week 3, on a training day (the start is 14 days back).
        program = programs[0] if number == 0 else programs[number % len(programs)]
        start = today - timedelta(days=14 if number == 0 else rng.randint(2, 20))
        enroll_member(member, program, start)
    member = ctx.members[0]
    if not member.generated_programs.exists():
        generate_program(
            member,
            goal="GET_FIT",
            days=3,
            equipment="DUMBBELLS",
            level="BEGINNER",
            minutes=45,
        )

    for offset in range(-13, 15):
        day = today + timedelta(days=offset)
        title, rx, scaled, cap, kind = DAILY[day.toordinal() % len(DAILY)]
        wod, _ = DailyWorkout.objects.get_or_create(
            date=day,
            defaults={
                "title": title,
                "rx_version": rx,
                "scaled_version": scaled,
                "time_cap": cap,
                "score_type": kind,
            },
        )
        if offset > 0 or wod.scores.exists():
            continue
        # The demo member has not posted today, so the form is there to try.
        players = ctx.members[1:] if offset == 0 else ctx.members
        for player in rng.sample(players, k=min(len(players), rng.randint(3, 6))):
            low, high = SCORES[wod.score_type]
            WODScore.objects.create(
                daily_workout=wod,
                member=player,
                score=Decimal(rng.randint(low, high)),
                is_rx=rng.random() < 0.6,
            )
