"""Form rules for trainers' hours, reviews and specialities."""

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.core.testing import form_error, make_trainer
from apps.trainers.forms import AvailabilityForm, TrainerProfileForm, TrainerReviewForm


class TrainerRuleTests(TestCase):
    def test_hours_need_all_fields(self):
        form = AvailabilityForm({"start_time": "10:00"}, trainer=make_trainer())
        self.assertTrue(form_error(form, "end_time"))
        self.assertTrue(form_error(form, "weekday"))

    def test_stars(self):
        form = TrainerReviewForm({"rating": 9})
        self.assertTrue(form_error(form, "rating"))
        form.cleaned_data = {"rating": 9}
        self.assertRaises(ValidationError, form.clean_rating)

    def test_speciality_id_no_table_can_hold(self):
        form = TrainerProfileForm(
            {"specializations": ["9" * 40]}, instance=make_trainer()
        )
        self.assertTrue(form_error(form, "specializations"))
