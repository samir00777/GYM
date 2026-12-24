from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.core.testing import (
    give_membership,
    make_member,
    make_trainer,
    make_user,
)
from apps.exercises.models import Exercise, MuscleGroup
from apps.exercises.services import load_library
from apps.programs.models import DailyWorkout, Program, ProgramWeek, WODScore
from apps.programs.services import (
    SUPPORT_MUSCLES,
    enroll_member,
    format_wod_score,
    generate_program,
    has_full_access,
    lighter_sets,
    loads,
    new_program_slug,
    read_program_plan,
    render_program_pdf,
    safe_exercises,
    save_program_plan,
    swap_exercise_for_injury,
    visible_programs,
    wod_scoreboard,
)


def make_program(author=None, *, days=3, weeks=4, **fields):
    """A published program whose weeks all repeat week 1."""
    squat = Exercise.objects.get(slug="back-squat")
    easier = Exercise.objects.get(slug="goblet-squat")
    number = Program.objects.count()
    program = Program.objects.create(
        **{
            "title": f"Program {number}",
            "slug": f"program-{number}",
            "goal": "BUILD_MUSCLE",
            "level": "BEGINNER",
            "days_per_week": days,
            "duration_weeks": weeks,
            "summary": "A plan.",
            "author": author,
            "is_published": True,
            **fields,
        }
    )
    line = {
        "exercise": squat,
        "sets": 5,
        "reps": "5",
        "target_rir": 2,
        "rest_seconds": 180,
        "tempo": "",
        "scaled_alternative": easier,
        "notes": "",
    }
    first = [
        {"title": f"Session {number}", "notes": "", "exercises": [line]}
        for number in range(1, days + 1)
    ]
    plan = [{"focus": "Start", "is_deload": False, "days": first}]
    plan += [{"focus": "", "is_deload": False, "days": None}] * (weeks - 1)
    save_program_plan(program, plan)
    return program


def muscle_ids(*slugs):
    return set(MuscleGroup.objects.filter(slug__in=slugs).values_list("pk", flat=True))


class ProgramsModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()
        cls.today = timezone.localdate()

    def generate(self, **changes):
        options = {
            "goal": "BUILD_MUSCLE",
            "days": 3,
            "equipment": "FULL_GYM",
            "level": "INTERMEDIATE",
            "minutes": 60,
            "avoid_ids": set(),
        }
        return generate_program(self.member, **{**options, **changes})

    def test_today_workout_follows_the_start_date(self):
        program = make_program()
        enrollment = enroll_member(self.member, program, self.today)
        self.assertEqual(enrollment.today_workout().title, "Session 1")
        self.assertEqual(enrollment.current_week(), 1)
        enrollment.start_date = self.today - timedelta(days=1)
        self.assertIsNone(enrollment.today_workout())
        enrollment.start_date = self.today - timedelta(days=9)
        self.assertEqual(enrollment.today_workout().day_number, 2)
        self.assertEqual(enrollment.current_week(), 2)
        enrollment.start_date = self.today - timedelta(days=28)
        self.assertIsNone(enrollment.today_workout())
        self.assertEqual(enrollment.progress_percent(), 100)
        enrollment.start_date = self.today + timedelta(days=2)
        self.assertEqual(enrollment.current_week(), 0)

    def test_only_one_program_is_active(self):
        first = enroll_member(self.member, make_program(), self.today)
        second = enroll_member(self.member, make_program(), self.today)
        first.refresh_from_db()
        self.assertEqual((first.is_active, second.is_active), (False, True))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.member.enrollments.create(program=first.program)

    def test_generator_fills_every_day_for_every_choice(self):
        """Any single injury, widened to linked muscles, still leaves full days."""
        from apps.assessments.services import LINKED_MUSCLES

        options = [
            (equipment, slug, linked)
            for equipment in ("FULL_GYM", "HOME", "DUMBBELLS", "BODYWEIGHT")
            for slug, linked in [("", ()), *LINKED_MUSCLES.items()]
        ]
        for equipment, slug, linked in options:
            avoid = muscle_ids(slug, *linked)
            with (
                self.subTest(equipment=equipment, injury=slug),
                patch("apps.programs.services._save_generated") as save,
            ):
                self.generate(
                    equipment=equipment, level="BEGINNER", days=4, avoid_ids=avoid
                )
                sessions = save.call_args.args[1]
                self.assertEqual(len(sessions), 4)
                for _, exercises in sessions:
                    self.assertGreaterEqual(len(exercises), 3)
                    self.assertEqual(len(exercises), len(set(exercises)))
                    self.assertFalse(any(loads(e, avoid) for e in exercises))

    def test_generator_respects_equipment_level_and_deload(self):
        program = self.generate(equipment="DUMBBELLS", level="BEGINNER")
        self.assertEqual(program.generated_for, self.member)
        self.assertFalse(program.is_published)
        self.assertEqual(program.weeks.count(), program.duration_weeks)
        used = Exercise.objects.filter(program_uses__day__week__program=program)
        kit = set(used.values_list("equipment__slug", flat=True))
        self.assertLessEqual(kit, {"dumbbells", "bodyweight"})
        self.assertEqual(set(used.values_list("difficulty", flat=True)), {"BEGINNER"})
        lifts = {
            week.is_deload: week.days.first().exercises.first()
            for week in program.weeks.filter(week_number__in=(3, 4))
        }
        self.assertLess(lifts[True].sets, lifts[False].sets)
        self.assertGreater(lifts[True].target_rir, lifts[False].target_rir)

    def test_longer_sessions_get_more_exercises(self):
        short, long = self.generate(minutes=30), self.generate(minutes=90)
        counts = [
            program.weeks.first().days.first().exercises.count()
            for program in (short, long)
        ]
        self.assertLess(*counts)

    def test_generator_varies_the_muscles_and_skips_small_helpers(self):
        for equipment in ("FULL_GYM", "DUMBBELLS"):
            week = self.generate(equipment=equipment).weeks.first()
            used = Exercise.objects.filter(program_uses__day__week=week)
            for exercise in used:
                with self.subTest(equipment=equipment, exercise=exercise.name):
                    targets = set(exercise.targets.values_list("slug", flat=True))
                    self.assertFalse(targets <= SUPPORT_MUSCLES)
        # With dumbbells there are too few presses for three days, so the free slot
        # goes to a part of the shoulder that had no work yet.
        parts = used.filter(primary_muscle__slug="shoulders").values_list(
            "targets__slug", flat=True
        )
        self.assertEqual(set(parts), {"front-delts", "side-delts"})

    def test_generator_refuses_when_nothing_is_safe(self):
        everything = set(MuscleGroup.objects.values_list("pk", flat=True))
        with self.assertRaises(ValidationError):
            self.generate(avoid_ids=everything)
        self.assertFalse(Program.objects.exists())

    def test_swap_for_injury(self):
        bench = Exercise.objects.get(slug="barbell-bench-press")
        self.assertEqual(swap_exercise_for_injury(bench, set()), bench)
        avoid = muscle_ids("chest", "shoulders")
        swap = swap_exercise_for_injury(bench, avoid)
        self.assertFalse(loads(swap, avoid))
        self.assertEqual(swap.primary_muscle.slug, "triceps")
        kit = set(swap.equipment.values_list("slug", flat=True))
        self.assertLessEqual(kit, {"barbell", "bench", "squat-rack", "bodyweight"})
        everything = set(MuscleGroup.objects.values_list("pk", flat=True))
        self.assertIsNone(swap_exercise_for_injury(bench, everything))

    def test_swaps_never_repeat_an_exercise_on_the_same_day(self):
        program = make_program()
        day = program.weeks.get(week_number=1).days.get(day_number=1)
        day.exercises.all().delete()
        names = ("overhead-press", "dumbbell-lateral-raise", "barbell-curl")
        for order, slug in enumerate(names):
            exercise = Exercise.objects.get(slug=slug)
            day.exercises.create(exercise=exercise, sets=3, reps="10", order=order)
        lines = safe_exercises(day.exercises.all(), muscle_ids("shoulders"))
        chosen = [line["exercise"] for line in lines if line["exercise"]]
        self.assertEqual(len(chosen), len(set(chosen)))
        self.assertEqual(lines[2]["exercise"].slug, "barbell-curl")
        self.assertIsNone(lines[2]["replaces"])
        self.assertTrue(lines[0]["replaces"])
        for exercise in chosen:
            self.assertFalse(loads(exercise, muscle_ids("shoulders")))

    def test_plan_repeats_and_lightens_weeks(self):
        program = make_program(weeks=3)
        plan = read_program_plan(program)
        self.assertEqual([week["days"] is None for week in plan], [False, True, True])
        day = program.weeks.get(week_number=2).days.get(day_number=1)
        plan[1]["is_deload"] = True
        save_program_plan(program, plan)
        self.assertEqual(
            program.weeks.get(week_number=2).days.get(day_number=1).pk, day.pk
        )
        line = day.exercises.get()
        self.assertEqual((line.sets, line.target_rir), (lighter_sets(5), 4))
        third = ProgramWeek.objects.get(program=program, week_number=3)
        self.assertEqual(third.days.first().exercises.get().sets, 5)
        self.assertEqual(read_program_plan(program), plan)
        save_program_plan(program, plan[:1])
        self.assertEqual(program.weeks.count(), 1)

    def test_visibility(self):
        trainer = make_trainer()
        public = make_program(trainer.user)
        draft = make_program(trainer.user, is_published=False)
        personal = self.generate()
        self.assertEqual(set(visible_programs()), {public})
        self.assertEqual(set(visible_programs(trainer.user)), {public, draft})
        self.assertEqual(set(visible_programs(self.member.user)), {public, personal})
        self.assertEqual(set(visible_programs(make_member().user)), {public})
        trainer.client_assignments.create(member=self.member)
        self.assertIn(personal, visible_programs(trainer.user))
        self.assertEqual(visible_programs(make_user("ADMIN")).count(), 3)

    def test_premium_needs_an_active_membership(self):
        program = make_program(is_premium=True)
        self.assertFalse(has_full_access(None, program))
        self.assertFalse(has_full_access(self.member.user, program))
        give_membership(self.member)
        self.assertTrue(has_full_access(self.member.user, program))
        self.assertTrue(has_full_access(make_trainer().user, program))

    def test_pdf_copes_with_other_scripts_and_markup(self):
        program = make_program(
            title="For\u00e7a · हिन्दी <b>& co", summary="Costs ₹500 \u2014 3\u00d75"
        )
        self.assertTrue(render_program_pdf(program).startswith(b"%PDF"))

    def test_reserved_slugs_are_not_used(self):
        self.assertEqual(new_program_slug("WOD"), "wod-program")
        self.assertEqual(new_program_slug("Leg day"), "leg-day")

    def test_wod_scoreboard_order(self):
        wod = DailyWorkout.objects.create(
            date=date(2026, 1, 5), title="Fran", rx_version="Go", score_type="TIME"
        )
        for seconds, is_rx in ((400, True), (300, False), (350, True), (350, True)):
            WODScore.objects.create(
                daily_workout=wod, member=make_member(), score=seconds, is_rx=is_rx
            )
        board = wod_scoreboard(wod)
        self.assertEqual(
            [(row["rank"], row["score"]) for row in board],
            [(1, "5:50"), (1, "5:50"), (3, "6:40"), (4, "5:00")],
        )
        wod.score_type = "WEIGHT"
        self.assertEqual(wod_scoreboard(wod)[0]["entry"].score, 400)
        self.assertEqual(format_wod_score(wod, Decimal("82.50")), "82.5 kg")
        self.assertEqual(format_wod_score(wod, Decimal("100")), "100 kg")
