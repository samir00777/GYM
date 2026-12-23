"""Import, habits and strength levels at their limits."""

from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import form_error, make_member
from apps.progress.forms import WearableImportForm
from apps.progress.models import StrengthStandard
from apps.progress.services import add_default_habits, import_wearable_csv

from .test_models import csv_file


class ProgressRuleTests(TestCase):
    def test_level_below_beginner(self):
        row = StrengthStandard(
            beginner=40, novice=60, intermediate=80, advanced=100, elite=120
        )
        self.assertEqual(row.level_for(39), "Untrained")
        self.assertEqual(row.level_for(100), "Advanced")

    def test_import_limits(self):
        member, file = make_member(), csv_file("Date,Steps\n2026-01-01,5000\n")
        with mock.patch("apps.progress.forms.MAX_CSV_MB", 0):
            form = WearableImportForm({}, {"csv_file": file})
            self.assertIn("or smaller", form_error(form, "csv_file"))
        with (
            mock.patch("apps.progress.services.MAX_CSV_ROWS", 0),
            self.assertRaisesMessage(ValidationError, "rows at a time"),
        ):
            import_wearable_csv(member, file)
        broken = csv_file('Date,Steps\n2026-01-01,"' + "9" * 200_000)
        with self.assertRaisesMessage(ValidationError, "not a readable CSV"):
            import_wearable_csv(member, broken)

    def test_wrong_habit_number_without_live_updates(self):
        member = make_member()
        add_default_habits(member)
        self.client.force_login(member.user)
        data = {"habit": member.habits.first().pk, "action": "log", "value": "-3"}
        answer = self.client.post(reverse("progress:habits"), data, follow=True)
        self.assertEqual(answer.status_code, 200)
        self.assertTrue(list(answer.context["messages"]))
