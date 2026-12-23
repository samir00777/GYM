"""The reminder command with the real jobs behind it, and rules for unusual moments."""

from datetime import time, timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.testing import make_member, make_trainer, make_user
from apps.notifications.channels import absolute_link
from apps.notifications.models import (
    Delivery,
    Notification,
    NotificationPreference,
    Reminder,
)
from apps.notifications.services import schedule_reminder, send_due_reminders
from apps.tours.tests.test_models import make_booking, make_slot
from apps.training.models import PTSession
from apps.training.tests.test_models import buy, run_session

from .test_models import at


class ReminderCommandTests(TestCase):
    def run_command(self):
        output = StringIO()
        call_command("send_due_reminders", stdout=output)
        return output.getvalue()

    @override_settings(SITE_URL="https://gym.example.com")
    def test_tours_and_sessions_are_reminded_once(self):
        booking = make_booking(make_slot(hours=20))
        member = make_member()
        purchase = buy(member, make_trainer(member.branch))
        session = run_session(purchase)
        soon = timezone.now() + timedelta(hours=3)
        PTSession.objects.filter(pk=session.pk).update(
            starts_at=soon, ends_at=soon + timedelta(hours=1)
        )
        Delivery.objects.all().delete()  # What the bookings themselves sent.
        for _ in range(2):
            self.run_command()
            self.assertEqual([m.to for m in mail.outbox], [[booking.email]])
            planned = Reminder.objects.filter(template_key="pt_session_soon")
            self.assertEqual(planned.count(), 2)
        self.assertIn("https://gym.example.com/tours/booking/", mail.outbox[0].body)
        PTSession.objects.filter(pk=session.pk).update(
            starts_at=timezone.now() + timedelta(hours=2)
        )
        planned.update(send_at=timezone.now())
        self.assertIn("Sent 2 reminders.", self.run_command())
        for user in (member.user, purchase.trainer.user):
            self.assertTrue(
                Notification.objects.filter(
                    user=user, title="PT session in 2 hours"
                ).exists()
            )

    def test_one_broken_job_does_not_stop_the_rest(self):
        with (
            mock.patch(
                "apps.tours.services.send_tour_reminders", side_effect=RuntimeError
            ),
            self.assertLogs("apps.notifications", "ERROR"),
            self.assertRaisesMessage(CommandError, "send_tour_reminders"),
        ):
            self.run_command()

    def test_one_broken_reminder_does_not_stop_the_rest(self):
        now = timezone.now()
        for number in range(2):
            data = {"title": f"Hello {number}", "message": "Text"}
            schedule_reminder(make_user(), "test", now, data)
        with (
            mock.patch(
                "apps.notifications.services.deliver_reminder",
                side_effect=[RuntimeError, None],
            ),
            self.assertLogs("apps.notifications", "ERROR"),
        ):
            self.assertEqual(send_due_reminders(), 1)
        sent = Reminder.objects.filter(sent=True).get()
        self.assertFalse(sent.send())

    def test_quiet_hours_within_one_day(self):
        rule = NotificationPreference(quiet_start=time(13), quiet_end=time(15))
        self.assertTrue(rule.in_quiet_hours(at(14)))
        self.assertFalse(rule.in_quiet_hours(at(15)))

    def test_outside_links_stay_as_they_are(self):
        link = "https://example.com/x"
        self.assertEqual(absolute_link(link), link)
