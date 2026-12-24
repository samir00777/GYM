from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises import demo
from apps.exercises.models import Exercise, Muscle, MuscleGroup
from apps.exercises.services import load_library

from .test_models import MUSCLES, custom_exercise


class ExercisesViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()

    def form_data(self, **changes):
        return {
            "name": "Sled push",
            "primary_muscle": MuscleGroup.objects.get(slug="quads").pk,
            "mechanics": "COMPOUND",
            "force": "PUSH",
            "difficulty": "BEGINNER",
            "instructions": "Load the sled.\nPush it.",
            **changes,
        }

    def test_list_filters_and_pages(self):
        url = reverse("exercises:list")
        response = self.client.get(url)
        self.assertContains(response, "Exercise library")
        self.assertEqual(len(response.context["exercises"]), 12)
        response = self.client.get(
            url, {"muscle": "glutes", "equipment": "bodyweight", "search": "bridge"}
        )
        names = [exercise.name for exercise in response.context["exercises"]]
        self.assertEqual(names, ["Glute bridge", "Single-leg glute bridge"])
        response = self.client.get(url, {"difficulty": "ADVANCED"})
        self.assertTrue(
            all(e.difficulty == "ADVANCED" for e in response.context["exercises"])
        )
        self.assertContains(
            self.client.get(url, {"search": "zzz"}), "No exercise matches"
        )
        self.assertEqual(self.client.get(url, {"muscle": "nope"}).status_code, 200)

    def test_live_filter_sends_only_the_results(self):
        url = reverse("exercises:list")
        response = self.client.get(url, headers={"HX-Request": "true"})
        self.assertNotContains(response, "<html")
        self.assertIn("HX-Request", response["Vary"])
        back = {"HX-Request": "true", "HX-History-Restore-Request": "true"}
        self.assertContains(self.client.get(url, headers=back), "<html")

    def test_detail_shows_steps_muscles_and_alternatives(self):
        exercise = Exercise.objects.get(slug="back-squat")
        response = self.client.get(exercise.get_absolute_url())
        self.assertContains(response, "How to do it")
        self.assertContains(response, 'data-muscle="vastus-lateralis" data-heat="4"')
        self.assertContains(response, 'data-muscle="glute-med" data-heat="0"')
        self.assertContains(response, "Teardrop above the knee")
        self.assertContains(response, exercise.video_search_url().split("?")[0])
        self.assertTrue(response.context["alternatives"])
        Exercise.objects.filter(pk=exercise.pk).update(
            video_url="https://youtu.be/abcdefghijk"
        )
        response = self.client.get(exercise.get_absolute_url())
        self.assertContains(response, "youtube-nocookie.com/embed/abcdefghijk")

    def test_detail_shows_own_records_to_members(self):
        exercise = Exercise.objects.get(slug="back-squat")
        self.client.force_login(self.member.user)
        self.assertContains(
            self.client.get(exercise.get_absolute_url()), "not logged a weight"
        )
        self.member.personal_records.create(
            exercise=exercise, record_type="MAX_WEIGHT", value=90
        )
        self.assertContains(self.client.get(exercise.get_absolute_url()), "90 kg on")

    def test_body_map_links_and_lists_exercises(self):
        url = reverse("exercises:muscle_map")
        response = self.client.get(url)
        self.assertContains(response, "All muscles")
        for muscle in Muscle.objects.all():
            shape = f'data-muscle="{muscle.slug}"'
            self.assertEqual(shape in response.text, not muscle.is_deep(), muscle.slug)
            self.assertContains(response, f'href="?muscle={muscle.slug}#')
        response = self.client.get(url, {"layer": "deep"})
        self.assertContains(response, 'data-muscle="inner-obliques"')
        self.assertNotContains(response, 'data-muscle="outer-obliques"')
        response = self.client.get(url, {"muscle": "calves"})
        self.assertContains(response, "Standing calf raise")
        self.assertEqual(
            set(response.context["selected"]), {"calf-outer", "calf-inner", "soleus"}
        )
        self.assertContains(self.client.get(url, {"muscle": "x"}), "All muscles</h2>")

    def test_body_map_shows_one_single_muscle(self):
        url = reverse("exercises:muscle_map")
        response = self.client.get(url, {"muscle": "side-delts"})
        self.assertContains(response, "Lateral deltoid")
        self.assertContains(response, "Dumbbell lateral raise")
        names = [exercise.name for exercise in response.context["exercises"]]
        self.assertNotIn("Dumbbell front raise", names)
        self.assertEqual(response.text.count('class="on"'), 2)  # front and back
        response = self.client.get(url, {"muscle": "inner-obliques"})
        self.assertTrue(response.context["deep"])
        self.assertContains(response, "Pallof press")

    def test_list_filters_by_group_single_muscle_and_anatomical_name(self):
        url = reverse("exercises:list")
        response = self.client.get(url, {"muscle": "soleus"})
        names = {exercise.name for exercise in response.context["exercises"]}
        self.assertIn("Bent-knee calf raise", names)
        self.assertNotIn("Leg press", names)
        self.assertEqual(len(names), response.context["paginator"].count)
        response = self.client.get(url, {"search": "sternocleidomastoid"})
        self.assertContains(response, "Chin tuck")
        self.assertContains(response, "Core, all")

    def test_card_figure_shows_the_exact_muscle(self):
        card = "exercises/_exercise_card.html"
        plank = Exercise.objects.get(slug="side-plank")
        html = render_to_string(card, {"exercise": plank})
        self.assertIn('class="is-main" href="/static/img/muscles/map', html)
        self.assertIn("#front-outer-obliques", html)
        self.assertNotIn("#front-upper-abs", html)
        html = render_to_string(card, {"exercise": custom_exercise(self.member.user)})
        self.assertIn("#front-rectus-femoris", html)

    def test_body_map_partial_can_be_used_to_pick(self):
        html = render_to_string("exercises/_body_map.html", {"selected": "chest"})
        self.assertIn('role="button" tabindex="0" data-muscle="chest"', html)
        self.assertEqual(html.count('aria-pressed="true"'), 1)
        for slug in MUSCLES:  # an injury is saved for a group
            self.assertIn(f'data-muscle="{slug}"', html)

    def test_custom_exercise_needs_member_or_trainer(self):
        url = reverse("exercises:custom_create")
        self.assertRedirects(
            self.client.get(url), f"{reverse('accounts:login')}?next={url}"
        )
        self.client.force_login(make_user("FRONT_DESK"))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(make_trainer().user)
        self.assertContains(self.client.get(url), "Add an exercise")

    def test_custom_exercise_is_saved_privately(self):
        self.client.force_login(self.member.user)
        url = reverse("exercises:custom_create")
        response = self.client.post(url, self.form_data())
        exercise = Exercise.objects.get(name="Sled push")
        self.assertRedirects(response, exercise.get_absolute_url())
        self.assertTrue(exercise.is_custom)
        self.assertEqual(exercise.created_by, self.member.user)
        self.client.logout()
        response = self.client.get(exercise.get_absolute_url())
        self.assertEqual(response.status_code, 404)

    def test_custom_exercise_rejects_taken_names(self):
        self.client.force_login(self.member.user)
        custom_exercise(self.member.user, "My lift")
        url = reverse("exercises:custom_create")
        for name in ("back  SQUAT", "my lift", ""):
            response = self.client.post(url, self.form_data(name=name))
            self.assertIn("name", response.context["form"].errors)

    def test_demo_loads_twice(self):
        ctx = SimpleNamespace(trainers=[make_trainer()], members=[self.member])
        demo.load(ctx)
        count = Exercise.objects.count()
        demo.load(ctx)
        self.assertEqual(Exercise.objects.count(), count)
        self.assertEqual(Exercise.objects.filter(is_custom=True).count(), 2)
