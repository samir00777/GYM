"""Logger rules: RPE, a set sent by two tabs, a workout finished twice."""

from unittest import mock
from uuid import uuid4

from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_member
from apps.exercises.models import Exercise
from apps.exercises.services import load_library
from apps.workouts.models import SetLog
from apps.workouts.services import _set_text, sync_sets

from .test_models import add_set, make_session


class WorkoutRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()
        cls.bench = Exercise.objects.get(slug="barbell-bench-press")

    def test_set_with_rpe(self):
        one = SetLog(exercise=self.bench, weight_kg=60, reps=5, rpe=8)
        self.assertEqual(_set_text(one), "60 kg x 5, RPE 8")
        self.assertEqual(_set_text(SetLog(weight_kg=0, reps=12)), "12 reps")

    def test_same_set_from_two_tabs_counts_once(self):
        session, code = make_session(self.member, ended=False), str(uuid4())
        row = {
            "client_id": code,
            "session": session.pk,
            "exercise": self.bench.pk,
            "weight_kg": "60",
            "reps": "5",
            "set_type": "WORKING",
        }
        with mock.patch("apps.workouts.services.log_set", side_effect=IntegrityError):
            result = sync_sets(self.member, [row])
        self.assertEqual((result["saved"], result["records"]), ([code], 0))

    def test_finishing_twice_shows_the_summary(self):
        session = make_session(self.member)
        add_set(session, self.bench, 60, 5)
        self.client.force_login(self.member.user)
        answer = self.client.post(reverse("workouts:finish", args=[session.pk]))
        self.assertRedirects(answer, reverse("workouts:summary", args=[session.pk]))
