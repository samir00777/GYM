"""Personal training rules for unusual moments: too late, cancelled, no trainer."""

from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import form_error, make_member, make_trainer, make_user
from apps.trainers.models import TrainerProfile
from apps.training import services
from apps.training.forms import CoachCheckInForm, SessionNoteForm

from .test_models import at, buy, make_package, open_every_day, run_session

LATER = "The trainer is busy then."


class TrainingRuleTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.trainer = make_trainer(self.member.branch)
        open_every_day(self.trainer)
        self.purchase = buy(self.member, self.trainer)

    def change(self, session, action, user=None):
        return services.change_session(session, action, user or self.trainer.user)

    def test_a_session_moves_only_forward(self):
        session = run_session(self.purchase)
        with self.assertRaisesMessage(ValidationError, "This time has passed"):
            self.change(session, "confirm")
        with self.assertRaisesMessage(ValidationError, "already started"):
            self.change(session, "cancel", self.member.user)
        form = SessionNoteForm({"trainer_notes": "Good"}, session=session)
        self.assertIn("Complete the session first", form_error(form))
        self.change(session, "complete", make_user("ADMIN"))
        with self.assertRaisesMessage(ValidationError, "Only a confirmed session"):
            self.change(session, "complete")
        with self.assertRaisesMessage(ValidationError, "cannot be cancelled"):
            self.change(session, "cancel")
        self.assertFalse(session.cancel())

    def test_sessions_a_role_may_see(self):
        session = run_session(self.purchase)
        for role, seen in (("ADMIN", 1), ("FRONT_DESK", 0), ("BRANCH_MANAGER", 0)):
            found = services.visible_sessions(make_user(role))
            self.assertEqual(len(found.filter(pk=session.pk)), seen, role)

    def test_no_reminder_for_a_session_within_two_hours(self):
        session = run_session(self.purchase, days_ago=0, hour=0)
        self.assertEqual(services.send_session_reminders([session]), 0)

    def test_problems_are_shown_on_the_page(self):
        self.client.force_login(self.member.user)
        package = make_package()
        self.trainer.is_accepting_clients = False
        self.trainer.save()
        url = reverse("training:purchase", args=[package.pk])
        answer = self.client.post(url, {"trainer": self.trainer.pk}, follow=True)
        self.assertContains(answer, "not taking new clients")
        url = reverse("training:session_request", args=[self.purchase.pk])
        starts_at = at(2, 10).strftime("%Y-%m-%dT%H:%M")
        with mock.patch(
            "apps.training.services.book_pt_session", side_effect=ValidationError(LATER)
        ):
            answer = self.client.post(url, {"starts_at": starts_at})
        self.assertContains(answer, LATER)

    def test_check_in_needs_a_trainer_and_real_numbers(self):
        form = CoachCheckInForm({"sleep_hours": 30}, member=self.member)
        self.assertIn("between 0 and 24", form_error(form, "sleep_hours"))
        self.client.force_login(self.member.user)
        nobody = TrainerProfile.objects.none()
        data = {"trainer": self.trainer.pk, "weight_kg": 70, "sleep_hours": 7}
        data |= {"energy": 3, "adherence": 90, "notes": "Good week"}
        url, real = reverse("training:checkin"), services.trainers_of(self.member)
        with mock.patch(
            "apps.training.services.trainers_of", side_effect=[real, nobody, nobody]
        ):
            answer = self.client.post(url, data)
        self.assertEqual(answer.status_code, 404)
        self.assertFalse(self.member.coach_checkins.exists())
        self.assertRedirects(self.client.post(url, data), url)
        self.assertTrue(self.member.coach_checkins.exists())

    def test_assign_page_opens_for_a_new_client(self):
        self.client.force_login(self.trainer.user)
        self.trainer.client_assignments.all().delete()
        url = reverse("training:assign", args=[self.member.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
