import re

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.body_map import DEEP_VIEWS, VIEWS
from apps.exercises.models import Exercise, Muscle, MuscleGroup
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
    "neck",
    "hip-flexors",
    "inner-thighs",
    "shins",
}
MAP = settings.BASE_DIR / "static" / "img" / "muscles" / "map.svg"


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

    def test_every_single_muscle_has_its_own_exercises(self):
        for muscle in Muscle.objects.prefetch_related("exercises__equipment"):
            with self.subTest(muscle=muscle.slug):
                exercises = muscle.exercises.all()
                self.assertGreaterEqual(len(exercises), 2)
                kits = [
                    {item.slug for item in exercise.equipment.all()}
                    for exercise in exercises
                ]
                self.assertIn({"bodyweight"}, kits)
                self.assertTrue(muscle.latin and muscle.action)

    def test_exact_muscles_fit_the_muscle_groups(self):
        exercises = Exercise.objects.select_related("primary_muscle").prefetch_related(
            "targets__group", "assists__group", "synergists", "stabilizers"
        )
        for exercise in exercises:
            with self.subTest(exercise=exercise.name):
                main = {muscle.group for muscle in exercise.targets.all()}
                helped = {muscle.group for muscle in exercise.assists.all()}
                self.assertIn(exercise.primary_muscle, main)
                self.assertEqual(
                    (main | helped) - {exercise.primary_muscle},
                    set(exercise.synergists.all()),
                )
                self.assertFalse(
                    set(exercise.targets.all()) & set(exercise.assists.all())
                )

    def test_every_muscle_is_drawn_and_every_shape_is_a_muscle(self):
        drawn = set(re.findall(r'<g id="([\w-]+)"', MAP.read_text(encoding="utf-8")))
        listed = {
            f"{view}-{slug}"
            for views in (VIEWS, DEEP_VIEWS)
            for view, slugs in views.items()
            for slug in slugs
        }
        figures = {"front", "back", "front-base", "back-base"}
        self.assertEqual(drawn, listed | figures)
        for layer, views in (("OUTER", VIEWS), ("DEEP", DEEP_VIEWS)):
            muscles = Muscle.objects.filter(layer=layer)
            self.assertEqual(
                {slug for slugs in views.values() for slug in slugs},
                set(muscles.values_list("slug", flat=True)),
            )

    def test_abs_obliques_and_shoulder_parts_are_separate(self):
        core = Muscle.objects.filter(group__slug="core")
        self.assertEqual(
            set(core.values_list("slug", flat=True)),
            {"upper-abs", "lower-abs", "outer-obliques", "inner-obliques", "deep-abs"},
        )
        raise_ = Exercise.objects.get(slug="dumbbell-lateral-raise")
        self.assertEqual([one.slug for one in raise_.targets.all()], ["side-delts"])
        names = set(MuscleGroup.objects.values_list("slug", flat=True)) & set(
            Muscle.objects.values_list("slug", flat=True)
        )
        self.assertEqual(names, set())  # ?muscle= must mean one thing

    def test_older_databases_get_the_exact_muscles_and_keep_their_text(self):
        tuck = Exercise.objects.get(slug="chin-tuck")
        tuck.targets.clear()
        Exercise.objects.filter(pk=tuck.pk).update(
            tips="My own tip",
            primary_muscle=MuscleGroup.objects.get(slug="upper-back"),
        )
        self.assertEqual(load_library()["updated"], 1)
        tuck.refresh_from_db()
        self.assertEqual(tuck.tips, "My own tip")
        self.assertEqual(tuck.primary_muscle.slug, "neck")
        self.assertEqual([one.slug for one in tuck.targets.all()], ["neck-front"])
        self.assertEqual(load_library()["updated"], 0)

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
        fly = Exercise.objects.get(slug="reverse-fly-machine").alternatives()[0]
        self.assertIn("rear-delts", [muscle.slug for muscle in fly.targets.all()])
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
        self.assertEqual(levels["vastus-lateralis"], 4)
        self.assertEqual((levels["glute-max"], levels["upper-abs"]), (2, 1))
        self.assertNotIn("glute-med", levels)
        # An exercise without exact muscles counts for the whole group.
        levels = muscle_role_levels(custom_exercise(make_member().user))
        self.assertEqual((levels["rectus-femoris"], len(levels)), (4, 4))
        self.assertIn("Chest", dict(exercise_choices()))


def open_null():
    from io import StringIO

    return StringIO()
