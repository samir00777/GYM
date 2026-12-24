"""Fitness programs and workout of the day: business logic."""

import unicodedata
from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch, Q, QuerySet
from django.utils import timezone
from django.utils.text import slugify

from apps.core.utils import generate_unique_slug
from apps.exercises.models import Exercise, MuscleGroup

from .models import (
    DailyWorkout,
    Program,
    ProgramDay,
    ProgramEnrollment,
    ProgramExercise,
    ProgramWeek,
)

# Words that are already pages under /programs/, so no program may use them.
RESERVED_SLUGS = ("mine", "wod", "generator", "builder")

# What each equipment level has. None means everything.
EQUIPMENT_SETS = {
    "FULL_GYM": None,
    "HOME": {
        "bodyweight",
        "dumbbells",
        "barbell",
        "bench",
        "squat-rack",
        "pull-up-bar",
        "kettlebell",
        "resistance-band",
    },
    "DUMBBELLS": {"bodyweight", "dumbbells"},
    "BODYWEIGHT": {"bodyweight"},
}
LEVEL_ORDER = {"BEGINNER": 0, "INTERMEDIATE": 1, "ADVANCED": 2}

# Main muscle of each slot, most important first. Short sessions stop early.
FULL_BODY = [
    (
        "Full body A",
        "quads chest upper-back hamstrings core shoulders biceps calves",
    ),
    (
        "Full body B",
        "hamstrings shoulders lats glutes core chest triceps calves",
    ),
    (
        "Full body C",
        "glutes upper-back chest quads core lats shoulders lower-back",
    ),
]
UPPER = [
    ("Upper body A", "chest upper-back shoulders lats triceps biceps core chest"),
    ("Upper body B", "lats shoulders chest upper-back biceps triceps core lats"),
]
LOWER = [
    ("Lower body A", "quads hamstrings glutes calves core quads lower-back glutes"),
    ("Lower body B", "hamstrings glutes quads lower-back core calves quads hamstrings"),
]
PUSH = ("Push", "chest shoulders triceps chest shoulders core triceps chest")
PULL = ("Pull", "upper-back lats biceps upper-back forearms lats biceps lower-back")
LEGS = ("Legs", "quads hamstrings glutes calves quads core glutes hamstrings")
SPLITS = {
    2: FULL_BODY[:2],
    3: FULL_BODY,
    4: [UPPER[0], LOWER[0], UPPER[1], LOWER[1]],
    5: [PUSH, PULL, LEGS, UPPER[1], LOWER[1]],
    6: [PUSH, PULL, LEGS, PUSH, PULL, LEGS],
}
# Where a slot goes when every exercise for its muscle is ruled out by an injury.
FALLBACK = "core glutes chest upper-back quads lats shoulders hamstrings calves triceps biceps forearms lower-back".split()

# Small helpers. Exercises that train nothing else fill a slot only when nothing is left.
SUPPORT_MUSCLES = {
    *("serratus", "pec-minor", "upper-traps", "multifidus"),
    *("infraspinatus", "supraspinatus", "subscapularis"),
}

# goal: (compound sets, reps, rest), (isolation sets, reps, rest), RIR, weeks
GOAL_RULES = {
    "LOSE_FAT": ((3, "10-12", 75), (3, "12-15", 45), 2, 6),
    "BUILD_MUSCLE": ((4, "6-10", 120), (3, "10-15", 75), 2, 8),
    "GAIN_STRENGTH": ((5, "3-6", 180), (3, "8-10", 90), 2, 8),
    "GET_FIT": ((3, "10-12", 60), (2, "12-15", 45), 3, 4),
}
HOLD_SECONDS = {"BEGINNER": "20-30s", "INTERMEDIATE": "30-45s", "ADVANCED": "45-60s"}
MIN_EXERCISES, MAX_EXERCISES = 3, 8


# --- Who may see what -----------------------------------------------------------------


def visible_programs(user=None) -> QuerySet:
    """Published programs, plus drafts and personal programs this person is part of."""
    allowed = Q(is_published=True, generated_for__isnull=True)
    if user is not None and user.is_authenticated:
        if user.role == "ADMIN":
            allowed = Q()
        else:
            allowed |= Q(author=user, generated_for__isnull=True)
        if user.is_member():
            member = user.member_profile
            allowed |= Q(generated_for=member)
            allowed |= Q(pk__in=member.enrollments.values("program"))
        elif user.is_trainer():
            clients = user.trainer_profile.client_assignments.filter(is_active=True)
            allowed |= Q(generated_for__in=clients.values("member"))
    return Program.objects.filter(allowed).select_related("category", "author")


def has_full_access(user, program: Program) -> bool:
    """Premium programs open in full with an active membership, or for gym staff."""
    if not program.is_premium:
        return True
    if user is None or not user.is_authenticated:
        return False
    return not user.is_member() or user.member_profile.has_active_membership()


def program_weeks() -> Prefetch:
    """Prefetch for a program's weeks, days and exercises."""
    exercises = ProgramExercise.objects.select_related(
        "exercise__primary_muscle", "scaled_alternative"
    ).prefetch_related(
        "exercise__synergists", "exercise__equipment", "scaled_alternative__synergists"
    )
    days = ProgramDay.objects.prefetch_related(Prefetch("exercises", exercises))
    return Prefetch(
        "weeks", ProgramWeek.objects.prefetch_related(Prefetch("days", days))
    )


# --- Enrolment ------------------------------------------------------------------------


def enroll_member(member, program: Program, start_date: date) -> ProgramEnrollment:
    """Start a program. The member's current program, if any, stops."""
    with transaction.atomic():
        member.enrollments.filter(is_active=True).update(is_active=False)
        return ProgramEnrollment.objects.create(
            member=member, program=program, start_date=start_date
        )


def week_plan(enrollment: ProgramEnrollment) -> list[dict]:
    """The seven days of the current program week, with rest days left empty."""
    program = enrollment.program
    number = max(1, enrollment.current_week())
    first = enrollment.start_date + timedelta(weeks=number - 1)
    days = {
        day.day_number: day
        for day in ProgramDay.objects.filter(
            week__program=program, week__week_number=number
        )
    }
    positions = [i * 7 // program.days_per_week for i in range(program.days_per_week)]
    today = timezone.localdate()
    plan = []
    for offset in range(7):
        day = days.get(positions.index(offset) + 1) if offset in positions else None
        when = first + timedelta(days=offset)
        plan.append({"date": when, "day": day, "is_today": when == today})
    return plan


# --- Injuries -------------------------------------------------------------------------


def loads(exercise: Exercise, avoid_ids: Iterable[int]) -> bool:
    """True when the exercise trains one of these muscles, as main muscle or helper."""
    avoid_ids = set(avoid_ids)
    if not avoid_ids:
        return False
    return exercise.primary_muscle_id in avoid_ids or any(
        muscle.pk in avoid_ids for muscle in exercise.synergists.all()
    )


def swap_library() -> list[Exercise]:
    """The exercises to choose swaps from. Pass it on when several days are checked."""
    return list(
        Exercise.objects.filter(is_custom=False)
        .select_related("primary_muscle")
        .prefetch_related("synergists", "equipment", "targets")
        .order_by("name")
    )


def _kit(exercise: Exercise) -> set[str]:
    return {item.slug for item in exercise.equipment.all()} or {"bodyweight"}


def swap_exercise_for_injury(
    exercise: Exercise,
    avoid_ids: Iterable[int],
    library: list[Exercise] | None = None,
    taken: Iterable[int] = (),
) -> Exercise | None:
    """A library exercise to do instead of one that loads an injured muscle.

    Returns the exercise itself when it is already safe, and None when nothing fits.
    The swap needs no other equipment than the original, and comes from the same main
    muscle, else from a helper muscle, else from the same half of the body. Exercises
    whose ids are in taken are already part of the day and are not offered again.
    """
    avoid_ids = set(avoid_ids)
    if not loads(exercise, avoid_ids):
        return exercise
    kit = _kit(exercise) | {"bodyweight"}
    helpers = {muscle.pk for muscle in exercise.synergists.all()}
    region = exercise.primary_muscle.body_region
    level = LEVEL_ORDER[exercise.difficulty]
    best, best_score = None, None
    for candidate in swap_library() if library is None else library:
        if candidate.pk == exercise.pk or candidate.pk in taken:
            continue
        if loads(candidate, avoid_ids):
            continue
        if not _kit(candidate) <= kit:
            continue
        muscle = candidate.primary_muscle
        if muscle.pk == exercise.primary_muscle_id:
            closeness = 0
        elif muscle.pk in helpers:
            closeness = 1
        elif muscle.body_region == region:
            closeness = 2
        else:
            continue
        score = (
            closeness,
            candidate.force != exercise.force,
            candidate.force == "STATIC",
            max(0, LEVEL_ORDER[candidate.difficulty] - level),
            candidate.mechanics != exercise.mechanics,
            candidate.name,
        )
        if best_score is None or score < best_score:
            best, best_score = candidate, score
    return best


def safe_exercises(
    items: Iterable[ProgramExercise],
    avoid_ids: set[int],
    library: list[Exercise] | None = None,
) -> list[dict]:
    """The lines of one program day for one person: what to do, and what it replaces.

    Each entry has item, exercise (None when it is best skipped) and replaces (the
    original exercise, or None when nothing changed). A swap never repeats an exercise
    that is on the day already.
    """
    if library is None:
        library = swap_library() if avoid_ids else []
    items, lines = list(items), []
    taken = {i.exercise_id for i in items if not loads(i.exercise, avoid_ids)}
    for item in items:
        exercise, original = item.exercise, None
        if loads(exercise, avoid_ids):
            original = exercise
            easier = item.scaled_alternative
            if easier and easier.pk not in taken and not loads(easier, avoid_ids):
                exercise = easier
            else:
                exercise = swap_exercise_for_injury(original, avoid_ids, library, taken)
            if exercise:
                taken.add(exercise.pk)
        lines.append({"item": item, "exercise": exercise, "replaces": original})
    return lines


def day_plan(day: ProgramDay, member) -> list[dict]:
    """What this member does on a program day, without what an injury rules out."""
    from apps.assessments.services import muscles_to_avoid

    items = day.exercises.select_related(
        "exercise__primary_muscle", "scaled_alternative__primary_muscle"
    ).prefetch_related(
        "exercise__synergists",
        "exercise__equipment",
        "scaled_alternative__synergists",
    )
    lines = safe_exercises(items, set(muscles_to_avoid(member)))
    return [line for line in lines if line["exercise"]]


# --- Program generator ----------------------------------------------------------------


def _pick(muscle: str, pool: list[Exercise], used: Counter, today: set, goal, level):
    """Best unused exercise for one slot, or None.

    used counts exercise ids and the slugs of the single muscles trained this week.
    """
    choices = [
        exercise
        for exercise in pool
        if exercise.primary_muscle.slug == muscle and exercise.pk not in today
    ]
    if not choices:
        return None

    def rank(exercise):
        gap = LEVEL_ORDER[level] - LEVEL_ORDER[exercise.difficulty]
        kit = _kit(exercise)
        targets = {one.slug for one in exercise.targets.all()}
        trained = sum(used[slug] for slug in targets) / max(1, len(targets))
        return (
            used[exercise.pk],
            exercise.force == "STATIC" and muscle not in ("core", "forearms"),
            bool(targets) and targets <= SUPPORT_MUSCLES,
            exercise.mechanics != "COMPOUND",
            exercise.mechanics != "COMPOUND" and trained,
            goal == "GAIN_STRENGTH" and "barbell" not in kit,
            kit == {"bodyweight"},
            gap,
            exercise.name,
        )

    return min(choices, key=rank)


def _easier(exercise: Exercise, pool: list[Exercise]) -> Exercise | None:
    """An easier exercise for the same muscle, to scale down to."""
    level = LEVEL_ORDER[exercise.difficulty]
    options = [
        other
        for other in pool
        if other.primary_muscle_id == exercise.primary_muscle_id
        and LEVEL_ORDER[other.difficulty] < level
        and other.force != "STATIC"
    ]
    return min(
        options,
        key=lambda other: (other.mechanics != exercise.mechanics, other.name),
        default=None,
    )


def _exercise_count(minutes: int, goal: str) -> int:
    """How many exercises fit, with 5 minutes to warm up and 40 seconds per set."""
    (sets, _, rest), (small_sets, _, small_rest) = GOAL_RULES[goal][:2]
    big = sets * (40 + rest) / 60
    small = small_sets * (40 + small_rest) / 60
    left, count = minutes - 5 - 2 * big, 2
    count += max(0, int(left // small))
    return max(MIN_EXERCISES, min(MAX_EXERCISES, count))


def generate_program(
    member,
    *,
    goal: str,
    days: int,
    equipment: str,
    level: str,
    minutes: int,
    avoid_ids: Iterable[int] = (),
) -> Program:
    """Build and save a personal program from simple rules.

    Exercises that train a muscle in avoid_ids are left out and their slots go to safe
    muscles. Effort climbs for three weeks (RIR drops), then every fourth week is
    lighter. Raises ValidationError when too few safe exercises are left.
    """
    avoid_ids = set(avoid_ids)
    allowed = EQUIPMENT_SETS[equipment]
    pool = [
        exercise
        for exercise in swap_library()
        if (allowed is None or _kit(exercise) <= allowed)
        and LEVEL_ORDER[exercise.difficulty] <= LEVEL_ORDER[level]
        and not loads(exercise, avoid_ids)
    ]
    count = _exercise_count(minutes, goal)
    used: Counter = Counter()
    sessions = []
    for title, slots in SPLITS[days]:
        today: dict[int, Exercise] = {}
        wanted = slots.split()
        for muscle in [*wanted[:count], *wanted[count:], *FALLBACK]:
            if len(today) == count:
                break
            exercise = _pick(muscle, pool, used, today.keys(), goal, level)
            if exercise:
                today[exercise.pk] = exercise
                used.update([exercise.pk, *(m.slug for m in exercise.targets.all())])
        if len(today) < MIN_EXERCISES:
            raise ValidationError(
                "There are not enough safe exercises for these choices. Pick more "
                "equipment, or ask a trainer for a rehab plan."
            )
        # Big lifts first, while you are fresh.
        ordered = sorted(today.values(), key=lambda one: one.mechanics != "COMPOUND")
        sessions.append((title, ordered))

    names = list(
        MuscleGroup.objects.filter(pk__in=avoid_ids).values_list("name", flat=True)
    )
    return _save_generated(
        member, sessions, pool, names, goal, days, equipment, level, minutes
    )


@transaction.atomic
def _save_generated(
    member, sessions, pool, avoided, goal, days, equipment, level, minutes
) -> Program:
    big, small, rir, weeks = GOAL_RULES[goal]
    goal_label = Program.Goal(goal).label
    summary = (
        f"{days} days a week for {weeks} weeks, about {minutes} minutes a session. "
        "Effort goes up for three weeks, then the fourth is lighter."
    )
    if avoided:
        summary += f" Leaves out exercises that train: {', '.join(avoided)}."
    program = Program.objects.create(
        title=f"{goal_label}, {days} days a week",
        slug=generate_unique_slug(
            Program, f"{goal_label} {days} days {member.member_code}"
        ),
        goal=goal,
        level=level,
        days_per_week=days,
        duration_weeks=weeks,
        minutes_per_session=minutes,
        equipment=equipment,
        summary=summary,
        generated_for=member,
    )
    phases = ["Learn the lifts", "Add a little weight", "Push hard", "Lighter week"]
    lines = []
    for number in range(1, weeks + 1):
        phase = (number - 1) % 4
        deload = phase == 3
        week = ProgramWeek.objects.create(
            program=program, week_number=number, focus=phases[phase], is_deload=deload
        )
        target = rir + 2 if deload else max(1, rir + 1 - phase)
        for index, (title, exercises) in enumerate(sessions, start=1):
            day = ProgramDay.objects.create(week=week, day_number=index, title=title)
            for order, exercise in enumerate(exercises, start=1):
                sets, reps, rest = big if exercise.mechanics == "COMPOUND" else small
                hold = exercise.force == "STATIC"
                lines.append(
                    ProgramExercise(
                        day=day,
                        exercise=exercise,
                        order=order,
                        sets=lighter_sets(sets) if deload else sets,
                        reps=HOLD_SECONDS[level] if hold else reps,
                        target_rir=None if hold else target,
                        rest_seconds=rest,
                        scaled_alternative=_easier(exercise, pool),
                    )
                )
    ProgramExercise.objects.bulk_create(lines)
    return program


# --- Program builder ------------------------------------------------------------------


def new_program_slug(title: str) -> str:
    """Free slug for a program that does not hide one of the program pages."""
    text = f"{title} program" if slugify(title) in RESERVED_SLUGS else title
    return generate_unique_slug(Program, text)


def lighter_sets(sets: int) -> int:
    """Sets in a deload week: about 60 percent, at least one."""
    return max(1, round(sets * 0.6))


def _lighter_days(days: list[dict]) -> list[dict]:
    """The same days for a deload week: fewer sets and two more reps in reserve."""
    return [
        {
            **day,
            "exercises": [
                {
                    **line,
                    "sets": lighter_sets(line["sets"]),
                    "target_rir": (
                        None
                        if line["target_rir"] is None
                        else min(5, line["target_rir"] + 2)
                    ),
                }
                for line in day["exercises"]
            ],
        }
        for day in days
    ]


LINE_FIELDS = (
    "exercise",
    "sets",
    "reps",
    "target_rir",
    "rest_seconds",
    "tempo",
    "scaled_alternative",
    "notes",
)


@transaction.atomic
def save_program_plan(program: Program, weeks: list[dict]) -> None:
    """Write the builder's weeks, days and exercises, replacing what was there.

    Each week is {"focus", "is_deload", "days"}; days=None repeats the last week that
    has its own days, made lighter when is_deload is set. Existing days keep their
    rows, so workouts already logged against them stay linked.
    """
    base: list[dict] = []
    lines = []
    for number, plan in enumerate(weeks, start=1):
        if plan["days"] is None:
            days = _lighter_days(base) if plan["is_deload"] else base
        else:
            days = base = plan["days"]
        week, _ = ProgramWeek.objects.update_or_create(
            program=program,
            week_number=number,
            defaults={"focus": plan["focus"], "is_deload": plan["is_deload"]},
        )
        for index, row in enumerate(days, start=1):
            day, _ = ProgramDay.objects.update_or_create(
                week=week,
                day_number=index,
                defaults={"title": row["title"], "notes": row["notes"]},
            )
            day.exercises.all().delete()
            lines += [
                ProgramExercise(day=day, order=order, **line)
                for order, line in enumerate(row["exercises"], start=1)
            ]
        week.days.filter(day_number__gt=len(days)).delete()
    program.weeks.filter(week_number__gt=len(weeks)).delete()
    ProgramExercise.objects.bulk_create(lines)


def read_program_plan(program: Program) -> list[dict]:
    """The saved program in the shape save_program_plan takes, repeats folded up."""
    full = Program.objects.prefetch_related(program_weeks()).get(pk=program.pk)
    base, weeks = None, []
    for week in full.weeks.all():
        days = [
            {
                "title": day.title,
                "notes": day.notes,
                "exercises": [
                    {field: getattr(line, field) for field in LINE_FIELDS}
                    for line in day.exercises.all()
                ],
            }
            for day in week.days.all()
        ]
        repeats = base is not None and days == (
            _lighter_days(base) if week.is_deload else base
        )
        if not repeats:
            base = days
        weeks.append(
            {
                "focus": week.focus,
                "is_deload": week.is_deload,
                "days": None if repeats else days,
            }
        )
    return weeks


# --- PDF ------------------------------------------------------------------------------


def _ascii(text) -> str:
    """Plain ASCII, safe for ReportLab's built-in fonts and its markup."""
    text = str(text)
    for symbol, plain in {
        "₹": "Rs ",
        "\u00d7": "x",
        "·": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
    }.items():
        text = text.replace(symbol, plain)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return escape(text)


def render_program_pdf(program: Program) -> bytes:
    """The whole program as an A4 PDF: a summary, then one table per training day."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    from apps.core.models import SiteSetting

    program = Program.objects.prefetch_related(program_weeks()).get(pk=program.pk)
    gym = _ascii(SiteSetting.load().gym_name)
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["BodyText"], fontSize=9, leading=11)
    head = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold")
    table_style = TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F5")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#D9DEE5")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
    )
    facts = [
        ("Goal", program.get_goal_display()),
        ("Level", program.get_level_display()),
        (
            "Length",
            f"{program.duration_weeks} weeks, {program.days_per_week} days a week",
        ),
        ("Session", f"about {program.minutes_per_session} minutes"),
        ("Equipment", program.get_equipment_display()),
    ]
    if program.author:
        facts.append(("Written by", program.author))
    story = [
        Paragraph(_ascii(program.title), styles["Title"]),
        Paragraph(_ascii(program.summary), styles["BodyText"]),
        Spacer(1, 4 * mm),
        *[Paragraph(f"<b>{name}:</b> {_ascii(value)}", cell) for name, value in facts],
        Spacer(1, 3 * mm),
        Paragraph(
            "RIR means reps in reserve: how many more reps you could have done.", cell
        ),
    ]
    titles = ["Exercise", "Sets x reps", "RIR", "Rest", "Easier option", "Your log"]
    widths = [52 * mm, 26 * mm, 12 * mm, 16 * mm, 38 * mm, 36 * mm]
    for week in program.weeks.all():
        label = f"Week {week.week_number}"
        if week.focus:
            label += f": {_ascii(week.focus)}"
        if week.is_deload:
            label += " (deload)"
        heading = [Paragraph(label, styles["Heading2"])]
        for day in week.days.all():
            rows = [[Paragraph(title, head) for title in titles]]
            for line in day.exercises.all():
                name = _ascii(line.exercise)
                details = ", ".join(
                    filter(None, [line.tempo and f"tempo {line.tempo}", line.notes])
                )
                if details:
                    name += f"<br/><font size=8>{_ascii(details)}</font>"
                rir = "-" if line.target_rir is None else str(line.target_rir)
                rows.append(
                    [
                        Paragraph(name, cell),
                        Paragraph(f"{line.sets} x {_ascii(line.reps)}", cell),
                        Paragraph(rir, cell),
                        Paragraph(f"{line.rest_seconds}s", cell),
                        Paragraph(_ascii(line.scaled_alternative or "-"), cell),
                        "",
                    ]
                )
            block = [Paragraph(_ascii(day), styles["Heading3"])]
            if day.notes:
                block.append(Paragraph(_ascii(day.notes), cell))
            block.append(Table(rows, colWidths=widths, style=table_style, repeatRows=1))
            story.append(KeepTogether([*heading, *block]))
            heading = []
        story += heading

    def footer(canvas, document):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(15 * mm, 10 * mm, gym)
        canvas.drawRightString(195 * mm, 10 * mm, f"Page {document.page}")

    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=_ascii(program.title),
        author=gym,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


# --- Workout of the day ---------------------------------------------------------------


def format_wod_score(wod: DailyWorkout, score: Decimal) -> str:
    """750 -> '12:30' for a timed workout, otherwise reps or kilos."""
    if wod.score_type == DailyWorkout.ScoreType.TIME:
        minutes, seconds = divmod(int(score), 60)
        return f"{minutes}:{seconds:02d}"
    number = f"{score.normalize():f}"
    return f"{number} kg" if wod.score_type == "WEIGHT" else f"{number} reps"


def wod_scoreboard(wod: DailyWorkout) -> list[dict]:
    """Ranked scores: Rx before scaled, then the best score. Equal scores share a rank."""
    order = "score" if wod.score_type == DailyWorkout.ScoreType.TIME else "-score"
    scores = wod.scores.select_related("member__user", "member__branch").order_by(
        "-is_rx", order, "created_at"
    )
    board, previous = [], None
    for position, entry in enumerate(scores, start=1):
        key = (entry.is_rx, entry.score)
        rank = board[-1]["rank"] if key == previous else position
        previous = key
        board.append(
            {
                "rank": rank,
                "entry": entry,
                "score": format_wod_score(wod, entry.score),
            }
        )
    return board
