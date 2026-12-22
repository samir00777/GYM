from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.models import Exercise
from apps.exercises.services import load_library
from apps.progress.models import ProgressPhoto, StrengthStandard
from apps.progress.services import (
    add_default_habits,
    build_monthly_recap,
    habit_week,
    import_wearable_csv,
    load_strength_standards,
    log_habit,
    photos_visible_to,
    save_measurement,
    strength_level,
    weight_trend,
)
from apps.workouts.tests.test_models import add_set, make_session


def csv_file(text, name="export.csv"):
    return SimpleUploadedFile(name, text.encode(), content_type="text/csv")


class ProgressModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        load_strength_standards()
        cls.member = make_member(height_cm=175, weight_kg=80)
        cls.today = timezone.localdate()

    def day(self, ago):
        return self.today - timedelta(days=ago)

    def test_bmi_needs_height_and_weight(self):
        row = save_measurement(self.member, self.today, {"weight_kg": Decimal("70")})
        self.assertEqual(row.bmi(), Decimal("22.9"))
        row.weight_kg = None
        self.assertIsNone(row.bmi())

    def test_weight_trend_averages_seven_days(self):
        for ago, weight in ((40, 90), (12, 82), (6, 80), (3, 81), (0, 79)):
            save_measurement(self.member, self.day(ago), {"weight_kg": Decimal(weight)})
        trend = weight_trend(self.member, days=30)
        self.assertEqual([row["weight"] for row in trend], [82, 80, 81, 79])
        self.assertEqual(
            [row["average"] for row in trend],
            [Decimal("82.0"), Decimal("81.0"), Decimal("80.5"), Decimal("80.0")],
        )
        self.assertEqual(weight_trend(make_member()), [])

    def test_second_entry_completes_the_day_and_updates_profile_and_goal(self):
        goal = self.member.goals.create(
            goal_type="WEIGHT", start_value=80, target_value=75, target_date=self.today
        )
        save_measurement(
            self.member, self.today, {"weight_kg": Decimal("78"), "waist_cm": None}
        )
        row = save_measurement(self.member, self.today, {"waist_cm": Decimal("85")})
        self.assertEqual((row.weight_kg, row.waist_cm), (78, 85))
        self.assertEqual(self.member.measurements.count(), 1)
        self.member.refresh_from_db()
        goal.refresh_from_db()
        self.assertEqual((self.member.weight_kg, goal.current_value), (78, 78))
        save_measurement(self.member, self.day(9), {"weight_kg": Decimal("82")})
        self.member.refresh_from_db()
        self.assertEqual(self.member.weight_kg, 78)

    def test_habit_week(self):
        add_default_habits(self.member)
        add_default_habits(self.member)
        self.assertEqual(self.member.habits.count(), 3)
        water = self.member.habits.get(name="Water")
        for ago, glasses in ((8, 9), (6, 8), (1, 7), (0, 10)):
            log_habit(water, self.day(ago), Decimal(glasses))
        with self.assertNumQueries(2):
            rows = habit_week(self.member)
        row = next(row for row in rows if row["habit"] == water)
        self.assertEqual(sum(day["met"] for day in row["week"]), 2)
        self.assertEqual((row["percent"], row["today"]["value"]), (29, 10))

    def test_strength_standards_rise_and_load_once(self):
        self.assertEqual(load_strength_standards(), 0)
        self.assertEqual(
            StrengthStandard.objects.values("exercise").distinct().count(), 4
        )
        for row in StrengthStandard.objects.all():
            steps = [
                row.beginner,
                row.novice,
                row.intermediate,
                row.advanced,
                row.elite,
            ]
            self.assertEqual(steps, sorted(set(steps)))

    def test_strength_level(self):
        bench = Exercise.objects.get(slug="barbell-bench-press")
        self.assertIsNone(strength_level(self.member, bench))
        self.member.user.gender = "M"
        result = strength_level(self.member, bench)
        self.assertEqual((result["one_rep_max"], result["level"]), (None, None))
        self.assertEqual(result["next_level"], "Beginner")
        add_set(make_session(self.member), bench, 80, 5)
        result = strength_level(self.member, bench)
        self.assertEqual(result["standard"].bodyweight_kg, 80)
        self.assertEqual((result["level"], result["next_value"]), ("Intermediate", 120))
        self.assertEqual(strength_level(self.member, bench, "F")["level"], "Advanced")
        plank = Exercise.objects.get(slug="plank")
        self.assertIsNone(strength_level(self.member, plank))

    def test_wearable_import(self):
        text = (
            "\ufeffDate,Step Count,Minutes Asleep,Weight (kg)\n"
            f'{self.day(2):%d/%m/%Y},"8,200",450,78.4\n'
            f"{self.day(1)} 00:00:00,6100,,\n"
            "yesterday,5000,,\n"
            f"{self.day(-3)},5000,,\n"
            f"{self.day(3)},none,-4,5\n\n"
        )
        for _ in range(2):
            result = import_wearable_csv(self.member, csv_file(text))
            self.assertEqual(
                result,
                {"days": 2, "steps": 2, "sleep": 1, "weight": 1, "skipped": [4, 5, 6]},
            )
        steps = self.member.habits.get(name="Steps")
        self.assertEqual(steps.logs.count(), 2)
        sleep = self.member.habits.get(name="Sleep").logs.get()
        self.assertEqual(sleep.value, Decimal("7.5"))
        self.assertEqual(self.member.measurements.get().weight_kg, Decimal("78.4"))

    def test_wearable_import_refuses_other_files(self):
        for text in ("", "Name,Age\nA,1\n", "Date\n2026-01-01\n"):
            with self.assertRaises(ValidationError):
                import_wearable_csv(self.member, csv_file(text))
        binary = SimpleUploadedFile("export.csv", b"\xff\xfe\x00\x81")
        with self.assertRaises(ValidationError):
            import_wearable_csv(self.member, binary)

    def test_monthly_recap(self):
        bench = Exercise.objects.get(slug="barbell-bench-press")
        sessions = [make_session(self.member) for _ in range(4)]
        for session, day in zip(sessions, (3, 4, 5, 20), strict=True):
            session.started_at = timezone.make_aware(
                timezone.datetime(2026, 3, day, 18)
            )
            session.ended_at = session.started_at + timedelta(minutes=50)
            session.save()
            add_set(session, bench, 60 + day, 5)
        recap = build_monthly_recap(self.member, 2026, 3)
        self.assertEqual(recap["month"], date(2026, 3, 1))
        self.assertEqual((recap["workouts"], recap["minutes"]), (4, 200))
        self.assertEqual(recap["volume_kg"], 5 * (63 + 64 + 65 + 80))
        self.assertEqual((recap["records"], recap["streak"]), (3, 3))
        self.assertEqual(recap["top_exercise"], "Barbell bench press")
        empty = build_monthly_recap(self.member, 2026, 4)
        self.assertEqual((empty["workouts"], empty["streak"]), (0, 0))

    def test_photos_are_for_the_member_and_their_trainer(self):
        photo = ProgressPhoto.objects.create(member=self.member, image="progress/a.png")
        self.assertEqual(photo.image.url, "/private-media/progress/a.png")
        trainer = make_trainer()
        self.assertEqual(list(photos_visible_to(self.member.user)), [photo])
        self.assertFalse(photos_visible_to(make_member().user))
        self.assertFalse(photos_visible_to(trainer.user, self.member))
        self.assertFalse(photos_visible_to(make_user("ADMIN"), self.member))
        trainer.client_assignments.create(member=self.member)
        self.assertEqual(list(photos_visible_to(trainer.user, self.member)), [photo])
