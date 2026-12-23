from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.testing import make_user
from apps.notifications.channels import BaseChannel, SMSChannel, WhatsAppChannel
from apps.notifications.models import (
    Delivery,
    Notification,
    NotificationPreference,
    Reminder,
)
from apps.notifications.services import (
    dispatch_to_channels,
    notify,
    schedule_birthday_wishes,
    schedule_reminder,
)

COMMAND = "apps.notifications.management.commands.send_due_reminders"


def at(hour, minute=0):
    day = timezone.localdate()
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def run_command():
    with (
        patch(f"{COMMAND}.send_tour_reminders", __name__="tours") as tours,
        patch(f"{COMMAND}.send_session_reminders", __name__="sessions") as sessions,
    ):
        call_command("send_due_reminders", verbosity=0, stdout=open_null())
    return tours, sessions


def open_null():
    from io import StringIO

    return StringIO()


class NotificationsModelTests(TestCase):
    def setUp(self):
        self.user = make_user(phone="9876543210")

    def prefer(self, **values):
        return NotificationPreference.objects.create(user=self.user, **values)

    def remind(self, minutes=-1, **values):
        return schedule_reminder(
            self.user,
            "class_tomorrow",
            timezone.now() + timedelta(minutes=minutes),
            {"title": "Yoga is tomorrow", "message": "At 7", "link": "/classes/"},
            **values,
        )

    def test_mark_read(self):
        notification = notify(self.user, "Hello")
        notification.mark_read()
        self.assertTrue(Notification.objects.get().is_read)
        self.assertEqual(str(notification), "Hello")

    def test_quiet_hours_hold_back_phone_channels_only(self):
        preference = self.prefer(
            sms_on=True, whatsapp_on=True, quiet_start=time(22), quiet_end=time(7)
        )
        for moment in (at(23), at(3)):
            self.assertFalse(preference.allows("sms", moment))
            self.assertFalse(preference.allows("whatsapp", moment))
            self.assertTrue(preference.allows("email", moment))
        self.assertTrue(preference.allows("sms", at(7)))

    def test_notify_saves_a_message_and_emails_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            notify(self.user, "Class booked", "Yoga at 7", "/classes/", "BOOKING")
            self.assertEqual(mail.outbox, [])
        self.assertEqual(Notification.objects.get().category, "BOOKING")
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn("Yoga at 7", mail.outbox[0].body)

    @override_settings(SITE_URL="https://gym.example")
    def test_email_has_a_full_link_when_the_site_address_is_known(self):
        dispatch_to_channels(self.user, "Class booked", "Yoga", "/classes/")
        self.assertIn("https://gym.example/classes/", mail.outbox[0].body)

    def test_notify_shortens_long_text_and_skips_inactive_people(self):
        notify(self.user, "x" * 500, "y" * 500)
        self.assertEqual(len(Notification.objects.get().title), 120)
        self.user.is_active = False
        self.assertEqual(dispatch_to_channels(self.user, "Hi", ""), [])

    def test_a_failing_channel_never_undoes_the_callers_work(self):
        self.prefer(sms_on=True)
        with (
            patch(
                "apps.notifications.channels.EmailChannel.send",
                side_effect=OSError("mail server is down"),
            ),
            self.assertLogs("apps.notifications.services", "ERROR"),
            self.captureOnCommitCallbacks(execute=True),
            transaction.atomic(),
        ):
            notify(self.user, "Payment received")
        self.assertTrue(Notification.objects.filter(title="Payment received").exists())

    def test_the_other_channels_still_run_after_a_failure(self):
        self.prefer(sms_on=True)
        with (
            patch("apps.notifications.channels.EmailChannel.send", side_effect=OSError),
            self.assertLogs("apps.notifications.services", "ERROR"),
            self.assertLogs("gainzfit.channels", "INFO") as sms,
        ):
            self.assertEqual(dispatch_to_channels(self.user, "Hi", "Text"), ["sms"])
        self.assertIn("9876543210", sms.output[0])

    def test_phone_channels_need_a_known_backend(self):
        with (
            override_settings(SMS_BACKEND="twilio"),
            self.assertRaisesMessage(ImproperlyConfigured, "SMS_BACKEND"),
        ):
            SMSChannel().send(Delivery(address="9876543210", body="Hi"))
        with (
            override_settings(WHATSAPP_BACKEND=""),
            self.assertRaisesMessage(ImproperlyConfigured, "WHATSAPP_BACKEND"),
        ):
            WhatsAppChannel().send(Delivery(address="9876543210", body="Hi"))
        with self.assertRaises(NotImplementedError):
            BaseChannel().send(Delivery())

    def test_same_dedupe_key_moves_a_waiting_reminder(self):
        first = self.remind(60, dedupe_key="class:1")
        second = self.remind(120, dedupe_key="class:1")
        self.assertEqual(first.pk, second.pk)
        self.assertGreater(second.send_at, first.send_at)
        self.assertTrue(second.send())
        self.remind(180, dedupe_key="class:1")
        self.assertFalse(Reminder.objects.filter(sent=False).exists())

    def test_command_sends_due_reminders_once(self):
        self.remind(-1)
        self.remind(30)
        tours, sessions = run_command()
        run_command()
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(Notification.objects.get().category, "BOOKING")
        self.assertEqual(Reminder.objects.filter(sent=False).count(), 1)
        tours.assert_called_once()
        sessions.assert_called_once()

    def test_command_drops_reminders_that_are_a_day_late(self):
        self.remind(-60 * 25)
        with self.assertLogs("apps.notifications.services", "WARNING"):
            run_command()
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Reminder.objects.filter(sent=False).exists())

    def test_command_reports_a_failed_job_but_still_sends(self):
        self.remind(-1)
        with (
            patch(
                f"{COMMAND}.send_tour_reminders",
                side_effect=RuntimeError,
                __name__="send_tour_reminders",
            ),
            patch(f"{COMMAND}.send_session_reminders", __name__="sessions"),
            self.assertLogs(COMMAND, "ERROR"),
            self.assertRaisesMessage(CommandError, "send_tour_reminders"),
        ):
            call_command("send_due_reminders", stdout=open_null())
        self.assertEqual(Notification.objects.count(), 1)

    def test_single_channel_reminder_falls_back_to_the_app(self):
        self.remind(-1, channel="sms").send()
        self.assertEqual(Notification.objects.count(), 1)
        self.prefer(sms_on=True)
        with (
            self.assertLogs("gainzfit.channels", "INFO"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.remind(-1, channel="sms").send()
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(mail.outbox, [])

    def test_birthday_wish_once_a_year(self):
        today = timezone.localdate()
        self.user.date_of_birth = today.replace(year=2000)
        self.user.save()
        make_user(date_of_birth=today.replace(year=2000) - timedelta(days=3))
        self.assertEqual(schedule_birthday_wishes(), 1)
        self.assertEqual(schedule_birthday_wishes(), 0)
        reminder = Reminder.objects.get()
        self.assertEqual(reminder.user, self.user)
        self.assertEqual(timezone.localtime(reminder.send_at).hour, 9)

    def test_leap_day_birthday_is_kept_on_28_february(self):
        self.user.date_of_birth = datetime(2004, 2, 29).date()
        self.user.save()
        self.assertEqual(schedule_birthday_wishes(datetime(2027, 2, 28).date()), 1)
        self.assertEqual(schedule_birthday_wishes(datetime(2028, 2, 28).date()), 0)
