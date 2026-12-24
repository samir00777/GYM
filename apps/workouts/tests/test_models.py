from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.models import Exercise, MuscleGroup
from apps.exercises.services import load_library
from apps.programs.tests.test_models import make_program
from apps.workouts.models import PersonalRecord, SetLog, WorkoutSession
from apps.workouts.services import (
    calculate_effort_points,
    current_records,
    detect_plateau,
    discard_workout,
    epley_1rm,
    exercise_history,
    find_plateaus,
    finish_workout,
    log_set,
    logger_data,
    month_calendar,
    muscle_volume_heatmap,
    remove_set,
    session_plan,
    start_workout,
    strength_history,
    suggest_next_weight,
    sync_sets,
    visible_sessions,
    with_totals,
)


def make_session(member, days_ago=0, ended=True, **fields):
    """A workout of one hour that many days ago."""
    started = timezone.now() - timedelta(days=days_ago, hours=2)
    session = WorkoutSession.objects.create(
        member=member, title="Workout", started_at=started, **fields
    )
    if ended:
        session.ended_at = started + timedelta(hours=1)
        WorkoutSession.objects.filter(pk=session.pk).update(ended_at=session.ended_at)
    return session


def add_set(session, exercise, weight=0, reps=5, **fields):
    set_log = SetLog(
        session=session,
        exercise=exercise,
        weight_kg=Decimal(str(weight)),
        reps=reps,
        **fields,
    )
    log_set(set_log)
    return set_log


class WorkoutsModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()
        cls.bench = Exercise.objects.get(slug="barbell-bench-press")
        cls.squat = Exercise.objects.get(slug="back-squat")

    def test_epley(self):
        self.assertEqual(epley_1rm(100, 1), Decimal("100.00"))
        self.assertEqual(epley_1rm(Decimal("100"), 10), Decimal("133.33"))
        self.assertEqual(epley_1rm(0, 10), 0)
        self.assertEqual(epley_1rm(100, 0), 0)

    def test_session_numbers(self):
        session = make_session(self.member)
        add_set(session, self.bench, 40, 10, set_type="WARM_UP")
        one = add_set(session, self.bench, 60, 8)
        add_set(session, self.bench, 60, 6)
        self.assertEqual(session.total_volume(), 840)
        self.assertEqual(session.duration_minutes(), 60)
        self.assertEqual(one.volume(), 480)
        self.assertEqual(one.estimated_1rm(), Decimal("76.00"))
        self.assertEqual(one.set_number, 2)
        listed = with_totals(WorkoutSession.objects.all()).get()
        self.assertEqual((listed.set_count, listed.volume), (2, 840))

    def test_finish_runs_once(self):
        session = make_session(self.member, ended=False)
        add_set(session, self.bench, 60, 8, rir=1)
        self.assertTrue(finish_workout(session))
        first_end = session.ended_at
        self.assertFalse(session.finish())
        self.assertEqual((session.ended_at, session.effort_points), (first_end, 3))

    def test_next_weight_follows_the_logged_reserve(self):
        cases = [
            ({"rir": 3}, "102.5"),
            ({"rir": 2}, "100"),
            ({"rir": 0}, "95"),
            ({"rpe": Decimal("7")}, "102.5"),
            ({"rpe": Decimal("8.5")}, "100"),
            ({"set_type": "FAILURE"}, "95"),
            ({}, "100"),
        ]
        for days_ago, (fields, expected) in enumerate(reversed(cases)):
            session = make_session(self.member, days_ago=len(cases) - days_ago)
            add_set(session, self.bench, 60, 10, rir=4)
            add_set(session, self.bench, 100, 5, **fields)
            with self.subTest(fields=fields):
                self.assertEqual(
                    suggest_next_weight(self.member, self.bench), Decimal(expected)
                )

    def test_next_weight_edge_cases(self):
        self.assertIsNone(suggest_next_weight(self.member, self.bench))
        session = make_session(self.member, days_ago=2)
        add_set(session, self.bench, 0, 20, rir=5)
        self.assertIsNone(suggest_next_weight(self.member, self.bench))
        add_set(session, self.squat, 10, 10, rir=4)
        # 2.5% of 10 kg is less than any plate, so it goes up by half a kilo.
        self.assertEqual(suggest_next_weight(self.member, self.squat), Decimal("10.5"))
        still_open = make_session(self.member, ended=False)
        add_set(still_open, self.squat, 50, 10, rir=4)
        self.assertEqual(suggest_next_weight(self.member, self.squat), Decimal("10.5"))
        self.assertEqual(suggest_next_weight(make_member(), self.squat), None)

    def test_history_holds_the_last_workout_of_each_exercise(self):
        add_set(make_session(self.member, days_ago=9), self.bench, 50, 8)
        add_set(make_session(self.member, days_ago=5), self.squat, 80, 5)
        latest = make_session(self.member, days_ago=2)
        add_set(latest, self.bench, 55, 8, rir=3)
        with self.assertNumQueries(1):
            history = exercise_history(self.member)
        self.assertEqual(set(history), {self.bench.pk, self.squat.pk})
        self.assertEqual(history[self.bench.pk]["sets"][0].weight_kg, 55)
        self.assertEqual(history[self.bench.pk]["suggestion"], Decimal("56.5"))

    def test_records_start_quietly_then_celebrate(self):
        session = make_session(self.member, ended=False)
        first = add_set(session, self.bench, 60, 5)
        self.assertFalse(first.is_pr)
        self.assertEqual(PersonalRecord.objects.count(), 2)
        self.assertFalse(add_set(session, self.bench, 60, 5).is_pr)
        self.assertFalse(add_set(session, self.bench, 90, 5, set_type="WARM_UP").is_pr)
        self.assertFalse(add_set(session, self.bench, 0, 50).is_pr)
        self.assertTrue(add_set(session, self.bench, 60, 6).is_pr)
        # A set of 20 says nothing about a one-rep max.
        self.assertFalse(add_set(session, self.bench, 55, 20).is_pr)
        heavier = add_set(session, self.bench, 65, 1)
        self.assertTrue(heavier.is_pr)
        standing = {r.record_type: r.value for r in current_records(self.member)}
        self.assertEqual(standing, {"MAX_WEIGHT": 65, "ONE_RM": Decimal("72.00")})

    def test_records_are_per_member(self):
        add_set(make_session(make_member()), self.bench, 150, 5)
        add_set(make_session(self.member, days_ago=3), self.bench, 60, 5)
        self.assertTrue(add_set(make_session(self.member), self.bench, 62, 5).is_pr)

    def test_removing_a_set_removes_its_record(self):
        add_set(make_session(self.member, days_ago=3), self.bench, 60, 5)
        session = make_session(self.member, ended=False)
        wrong = add_set(session, self.bench, 600, 5)
        right = add_set(session, self.bench, 62, 5)
        self.assertFalse(right.is_pr)
        remove_set(wrong)
        right.refresh_from_db()
        self.assertEqual((right.is_pr, right.set_number), (True, 1))
        best = current_records(self.member).get(record_type="MAX_WEIGHT")
        self.assertEqual(best.value, 62)
        discard_workout(session)
        best = current_records(self.member).get(record_type="MAX_WEIGHT")
        self.assertEqual(best.value, 60)

    def test_effort_points(self):
        session = make_session(self.member)
        add_set(session, self.bench, 40, 10, set_type="WARM_UP", rir=0)
        add_set(session, self.bench, 60, 8, rir=4)
        add_set(session, self.bench, 60, 8, rir=2)
        add_set(session, self.bench, 60, 8, rpe=Decimal("9.5"))
        add_set(session, self.bench, 60, 8, set_type="FAILURE")
        add_set(session, self.bench, 60, 8)
        self.assertEqual(calculate_effort_points(session), 1 + 2 + 3 + 3 + 1)

    def test_heatmap_for_a_session_and_a_member(self):
        session = make_session(self.member)
        for _ in range(4):
            add_set(session, self.squat, 80, 5)
        add_set(session, self.squat, 40, 5, set_type="WARM_UP")
        add_set(make_session(self.member, days_ago=20), self.bench, 60, 5)
        heatmap = muscle_volume_heatmap(session)
        self.assertEqual(heatmap["rows"][0]["name"], "Quads")
        self.assertEqual(heatmap["rows"][0]["sets"], 4)
        names = {row["name"] for row in heatmap["rows"]}
        self.assertEqual(names, {"Quads", "Glutes", "Hamstrings", "Inner thighs"})
        levels = heatmap["levels"]
        self.assertEqual((levels["vastus-lateralis"], levels["glute-max"]), (4, 2))
        self.assertNotIn("glute-med", levels)
        self.assertEqual(muscle_volume_heatmap(self.member), heatmap)
        self.assertIn(
            "middle-chest", muscle_volume_heatmap(self.member, days=30)["levels"]
        )
        self.assertEqual(muscle_volume_heatmap(make_member())["rows"], [])

    def test_plateau(self):
        add_set(make_session(self.member, days_ago=30), self.bench, 80, 5)
        add_set(make_session(self.member, days_ago=10), self.bench, 80, 5)
        self.assertIsNone(detect_plateau(self.member, self.bench))
        add_set(make_session(self.member, days_ago=3), self.bench, 77.5, 5)
        plateau = detect_plateau(self.member, self.bench)
        self.assertEqual(plateau["best"], epley_1rm(80, 5))
        self.assertEqual(plateau["swap"].primary_muscle.slug, "chest")
        injury = self.member.injuries.create(
            muscle_group=self.bench.primary_muscle, pain_level=4
        )
        self.assertIsNone(detect_plateau(self.member, self.bench)["swap"])
        injury.resolve()
        self.assertEqual(
            [one["exercise"] for one in find_plateaus(self.member)], [self.bench]
        )
        add_set(make_session(self.member, days_ago=1), self.bench, 82.5, 5)
        self.assertIsNone(detect_plateau(self.member, self.bench))
        self.assertEqual(len(strength_history(self.member, self.bench)), 4)

    def test_start_reuses_an_open_workout_and_closes_forgotten_ones(self):
        session, created = start_workout(self.member)
        self.assertTrue(created)
        self.assertEqual(start_workout(self.member), (session, False))
        add_set(session, self.bench, 60, 5)
        old = timezone.now() - timedelta(hours=20)
        WorkoutSession.objects.filter(pk=session.pk).update(started_at=old)
        second, created = start_workout(self.member)
        self.assertTrue(created)
        session.refresh_from_db()
        self.assertIsNotNone(session.ended_at)
        WorkoutSession.objects.filter(pk=second.pk).update(started_at=old)
        start_workout(self.member)
        self.assertFalse(WorkoutSession.objects.filter(pk=second.pk).exists())

    def test_plan_counts_sets_and_swaps_for_injuries(self):
        day = make_program().weeks.first().days.first()
        session = make_session(self.member, ended=False, program_day=day)
        add_set(session, self.squat, 80, 5)
        add_set(session, self.squat, 40, 5, set_type="WARM_UP")
        [line] = session_plan(session)
        self.assertEqual((line["exercise"], line["done"]), (self.squat, 1))
        data = logger_data(session, [line])
        self.assertEqual(data["exercises"][self.squat.pk]["rest"], 180)
        self.member.injuries.create(
            muscle_group=MuscleGroup.objects.get(slug="quads"), pain_level=4
        )
        [line] = session_plan(session)
        self.assertEqual(line["replaces"], self.squat)
        self.assertNotEqual(line["exercise"], self.squat)

    def test_sync_is_idempotent_and_checked(self):
        session = make_session(self.member, ended=False)
        closed = make_session(self.member, days_ago=10)
        foreign = make_session(make_member(), ended=False)

        def row(**changes):
            return {
                "client_id": str(uuid4()),
                "session": session.pk,
                "exercise": self.bench.pk,
                "set_type": "WORKING",
                "weight_kg": "60",
                "reps": "5",
                "rir": None,
                **changes,
            }

        good, better = row(), row(weight_kg=65, reps=5, rir=2)
        bad = [
            row(reps=0),
            row(weight_kg="a lot"),
            row(session=closed.pk),
            row(session=foreign.pk),
            row(session=[1]),
            row(exercise=0),
            row(client_id=""),
            row(client_id="x" * 41),
            "nonsense",
        ]
        result = sync_sets(self.member, [good, better, *bad])
        self.assertEqual(result["saved"], [good["client_id"], better["client_id"]])
        self.assertEqual(len(result["rejected"]), len(bad))
        self.assertEqual(result["records"], 1)
        again = sync_sets(self.member, [good, better])
        self.assertEqual(again["saved"], result["saved"])
        self.assertEqual(session.sets.count(), 2)
        stolen = sync_sets(foreign.member, [good])
        self.assertEqual((stolen["saved"], len(stolen["rejected"])), ([], 1))

    def test_late_sync_updates_effort_points(self):
        session = make_session(self.member)
        sync_sets(
            self.member,
            [
                {
                    "client_id": "late",
                    "session": session.pk,
                    "exercise": self.bench.pk,
                    "set_type": "WORKING",
                    "reps": 5,
                    "rir": 0,
                }
            ],
        )
        session.refresh_from_db()
        self.assertEqual(session.effort_points, 3)

    def test_calendar_and_visibility(self):
        session = make_session(self.member)
        day = timezone.localdate(session.started_at)
        cells = [
            cell
            for week in month_calendar(self.member, day.year, day.month)
            for cell in week
        ]
        self.assertEqual([cell["date"] for cell in cells if cell["sessions"]], [day])
        trainer = make_trainer()
        self.assertFalse(visible_sessions(trainer.user).exists())
        trainer.client_assignments.create(member=self.member)
        self.assertEqual(list(visible_sessions(trainer.user)), [session])
        self.assertFalse(visible_sessions(make_user("ADMIN")).exists())
