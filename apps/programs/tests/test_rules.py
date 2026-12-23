"""Program rules at their limits: dates, scores, rest, PDF details and easier moves."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.core.testing import form_error, make_trainer
from apps.exercises.models import Exercise
from apps.exercises.services import load_library
from apps.programs.forms import EnrollForm, ProgramExerciseForm, WODScoreForm
from apps.programs.models import DailyWorkout
from apps.programs.services import (
    render_program_pdf,
    safe_exercises,
    swap_exercise_for_injury,
)

from .test_models import make_program, muscle_ids


class ProgramRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()

    def test_start_within_sixty_days(self):
        day = timezone.localdate() + timedelta(days=61)
        form = EnrollForm({"start_date": day})
        self.assertIn("next 60 days", form_error(form, "start_date"))

    def test_scores_in_kilos(self):
        wod = DailyWorkout(
            score_type="WEIGHT", title="Heavy", date=timezone.localdate()
        )
        form = WODScoreForm({"score": "102.5"}, wod=wod)
        self.assertEqual(form.fields["score"].label, "Weight in kg")
        form.is_valid()
        self.assertEqual(form.cleaned_data["score"], Decimal("102.50"))
        for text, problem in (("heavy", "Enter a number"), ("NaN", "smaller number")):
            form = WODScoreForm({"score": text}, wod=wod)
            self.assertIn(problem, form_error(form, "score"))

    def test_rest_has_a_limit(self):
        form = ProgramExerciseForm({"rest_seconds": 2000})
        self.assertTrue(form_error(form, "rest_seconds"))

    def test_pdf_has_author_notes_tempo_and_deload(self):
        program = make_program(make_trainer().user, weeks=1)
        week = program.weeks.get()
        week.is_deload = True
        week.save()
        day = week.days.first()
        day.notes = "Warm up first."
        day.save()
        day.exercises.update(tempo="3-1-1", notes="Slow down")
        from reportlab.platypus import Paragraph

        with mock.patch("reportlab.platypus.Paragraph", wraps=Paragraph) as text:
            self.assertTrue(render_program_pdf(program).startswith(b"%PDF"))
        written = str(text.call_args_list)
        for part in ("Written by", "(deload)", "Warm up first.", "tempo 3-1-1"):
            self.assertIn(part, written)

    def test_the_easier_option_is_the_first_choice_for_an_injury(self):
        day = make_program(weeks=1).weeks.get().days.first()
        line = day.exercises.first()
        line.exercise = Exercise.objects.get(slug="overhead-press")
        line.scaled_alternative = Exercise.objects.get(slug="barbell-curl")
        line.save()
        chosen = safe_exercises([line], muscle_ids("shoulders"))[0]
        self.assertEqual(chosen["exercise"], line.scaled_alternative)
        self.assertEqual(chosen["replaces"], line.exercise)

    def test_swap_stays_with_the_same_muscle_when_only_a_helper_hurts(self):
        squat = Exercise.objects.get(slug="back-squat")
        easy = Exercise.objects.create(
            name="Wall sit test",
            slug="wall-sit-test",
            primary_muscle=squat.primary_muscle,
        )
        helpers = set(squat.synergists.values_list("pk", flat=True))
        self.assertTrue(helpers)
        self.assertEqual(swap_exercise_for_injury(squat, helpers, [easy]), easy)
