from django.core.management import call_command
from django.test import TestCase

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.models import Exercise, MuscleGroup
from apps.exercises.services import (
    exercise_choices,
    load_library,
    muscle_role_levels,
    new_exercise_slug,
    visible_exercises,
)
from apps.progress.models import StrengthStandard

MUSCLES = {
    "chest",
    "upper-back",
    "lats",
    "shoulders",
    "biceps",
    "triceps",
    "forearms",
    "core",
    "lower-back",
    "glutes",
    "quads",
    "hamstrings",
    "calves",
}


def custom_exercise(user, name="Sled push"):
    return Exercise.objects.create(
        name=name,
        slug=new_exercise_slug(name),
        primary_muscle=MuscleGroup.objects.get(slug="quads"),
        instructions="Push the sled.",
        is_custom=True,
        created_by=user,
    )


class ExercisesModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()

    def test_library_covers_every_muscle_without_equipment(self):
        self.assertEqual(
            set(MuscleGroup.objects.values_list("slug", flat=True)), MUSCLES
        )
        bodyweight = {
            exercise.primary_muscle.slug
            for exercise in Exercise.objects.prefetch_related("equipment")
            if [item.slug for item in exercise.equipment.all()] == ["bodyweight"]
        }
        self.assertEqual(bodyweight, MUSCLES)

    def test_every_library_exercise_is_complete(self):
        exercises = Exercise.objects.prefetch_related("equipment")
        self.assertGreaterEqual(len(exercises), 60)
        for exercise in exercises:
            with self.subTest(exercise=exercise.name):
                self.assertGreaterEqual(len(exercise.instructions.splitlines()), 3)
                self.assertTrue(exercise.tips and exercise.common_mistakes)
                self.assertTrue(exercise.equipment.all())
                self.assertEqual(exercise.video_url, "")

    def test_loading_twice_changes_nothing_and_update_restores_text(self):
        before = Exercise.objects.count()
        squat = Exercise.objects.get(slug="back-squat")
        Exercise.objects.filter(pk=squat.pk).update(
            tips="Edited", video_url="https://youtu.be/abcdefghijk"
        )
        call_command("load_exercises", stdout=open_null())
        squat.refresh_from_db()
        self.assertEqual((Exercise.objects.count(), squat.tips), (before, "Edited"))
        standards = StrengthStandard.objects.count()
        self.assertGreater(standards, 0)
        call_command("load_exercises", "--update", stdout=open_null())
        squat.refresh_from_db()
        self.assertNotEqual(squat.tips, "Edited")
        self.assertEqual(squat.video_url, "https://youtu.be/abcdefghijk")
        self.assertEqual(StrengthStandard.objects.count(), standards)

    def test_alternatives_and_video_links(self):
        squat = Exercise.objects.get(slug="back-squat")
        self.assertTrue(
            all(e.primary_muscle.slug == "quads" for e in squat.alternatives())
        )
        self.assertNotIn(squat, squat.alternatives())
        first = Exercise.objects.get(slug="overhead-press").alternatives()[0]
        self.assertEqual((first.mechanics, first.force), ("COMPOUND", "PUSH"))
        self.assertEqual(squat.embed_url(), "")
        self.assertIn("Back+squat", squat.video_search_url())
        squat.video_url = "https://www.youtube.com/watch?v=abcdefghijk"
        self.assertTrue(squat.embed_url().endswith("/embed/abcdefghijk"))

    def test_custom_exercises_are_seen_by_author_and_coach_only(self):
        member, trainer, stranger = make_member(), make_trainer(), make_member()
        exercise = custom_exercise(member.user)
        self.assertIn(exercise, visible_exercises(member.user))
        for user in (None, stranger.user, trainer.user):
            self.assertNotIn(exercise, visible_exercises(user))
        trainer.client_assignments.create(member=member)
        self.assertIn(exercise, visible_exercises(trainer.user))
        from_coach = custom_exercise(trainer.user, "Coach special")
        self.assertIn(from_coach, visible_exercises(member.user))
        self.assertIn(exercise, visible_exercises(make_user("ADMIN")))

    def test_helpers(self):
        self.assertEqual(new_exercise_slug("New"), "new-exercise")
        self.assertEqual(new_exercise_slug("Back squat"), "back-squat-2")
        levels = muscle_role_levels(Exercise.objects.get(slug="back-squat"))
        self.assertEqual((levels["quads"], levels["glutes"], levels["core"]), (4, 2, 1))
        self.assertIn("Chest", dict(exercise_choices()))


def open_null():
    from io import StringIO

    return StringIO()
