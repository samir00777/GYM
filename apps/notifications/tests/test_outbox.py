"""B9: a message that could not be sent is tried again and then shown to the staff."""

from base64 import b64encode
from datetime import timedelta
from smtplib import SMTPServerDisconnected
from unittest.mock import patch

from django.core import mail
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import make_branch, make_member, make_trainer, make_user
from apps.notifications import services
from apps.notifications.models import Delivery

SEND = "apps.notifications.channels.EmailChannel.send"
PAGE = "/notifications/deliveries/"


class OutboxTests(TestCase):
    def queue(self, **values):
        values = {
            "address": "asha@example.com",
            "subject": "Hi",
            "body": "Text",
        } | values
        return services.queue_message("email", **values)

    def broken_try(self, delivery, at=None):
        """One try with a broken mail server."""
        with (
            patch("django.utils.timezone.now", return_value=at or timezone.now()),
            patch(SEND, side_effect=SMTPServerDisconnected("no answer")),
            self.assertLogs("apps.notifications.services", "ERROR"),
        ):
            self.assertFalse(services.send_delivery(delivery))
        delivery.refresh_from_db()

    def give_up(self, delivery):
        while delivery.status != "FAILED":
            self.broken_try(delivery, delivery.next_try_at + timedelta(seconds=1))
        return delivery

    def test_message_leaves_after_the_commit_and_forgets_its_text(self):
        with self.captureOnCommitCallbacks(execute=True):
            delivery = self.queue(
                subject="Two\nlines",
                html="<b>Text</b>",
                attachments=[
                    ("a.pdf", b"%PDF", "application/pdf"),
                    ("a.ics", "BEGIN", "text/calendar"),
                ],
            )
            self.assertEqual(mail.outbox, [])
        (letter,) = mail.outbox
        self.assertEqual((letter.subject, letter.body), ("Two lines", "Text"))
        self.assertEqual(letter.attachments[0][1], b"%PDF")
        self.assertEqual(letter.attachments[1][1], "BEGIN")
        delivery.refresh_from_db()
        self.assertEqual((delivery.status, delivery.body), ("SENT", ""))
        self.assertEqual((delivery.html, delivery.attachments), ("", []))
        self.assertFalse(services.send_delivery(delivery))
        self.assertEqual(len(mail.outbox), 1)

    def test_rolled_back_work_sends_nothing(self):
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    self.queue()
                    raise ValueError
            except ValueError:
                pass
        self.assertEqual((mail.outbox, Delivery.objects.count()), ([], 0))

    def test_b9_failed_mail_server_leaves_a_visible_message(self):
        user = make_user(is_email_verified=False)
        with (
            patch(SEND, side_effect=ConnectionRefusedError("mail server is down")),
            self.assertLogs("apps.notifications.services", "ERROR"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.client.post(reverse("accounts:password_reset"), {"email": user.email})
        delivery = Delivery.objects.get()
        self.assertEqual((delivery.status, delivery.attempts), ("WAITING", 1))
        self.assertIn("mail server is down", delivery.error)
        later = timezone.now() + timedelta(minutes=2)
        with patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(services.send_waiting(), 1)
        self.assertIn("/accounts/password/reset/", mail.outbox[0].body)

    def test_waits_get_longer_and_then_it_is_given_up(self):
        delivery, waits = self.queue(), []
        for _ in range(4):
            now = delivery.next_try_at + timedelta(seconds=1)
            self.broken_try(delivery, now)
            waits.append(round((delivery.next_try_at - now).total_seconds() / 60))
        self.assertEqual((waits, delivery.status), ([1, 5, 30, 120], "WAITING"))
        self.broken_try(delivery, delivery.next_try_at + timedelta(seconds=1))
        self.assertEqual((delivery.status, delivery.attempts), ("FAILED", 5))
        self.assertEqual(services.send_waiting(), 0)

    def test_two_processes_send_one_message(self):
        delivery = self.queue()
        same = Delivery.objects.get(pk=delivery.pk)
        with patch(
            SEND, side_effect=lambda _: services.send_delivery(same) and ""
        ) as send:
            self.assertTrue(services.send_delivery(delivery))
        send.assert_called_once()

    def test_message_of_a_crashed_process_is_sent_later(self):
        self.queue()
        Delivery.objects.update(next_try_at=timezone.now() + services.CLAIM)
        self.assertEqual(services.send_waiting(), 0)
        later = timezone.now() + services.CLAIM + timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(services.send_waiting(), 1)

    def test_after_a_day_nobody_needs_it_unasked(self):
        delivery = self.queue()
        Delivery.objects.update(next_try_at=timezone.now() - timedelta(hours=25))
        with self.assertLogs("apps.notifications.services", "ERROR"):
            self.assertEqual(services.send_waiting(), 0)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, "FAILED")
        self.assertTrue(services.send_again(delivery))

    def test_same_key_is_sent_once(self):
        first, second = self.queue(dedupe_key="a"), self.queue(dedupe_key="a")
        self.assertEqual(first, second)

    def test_old_messages_are_forgotten(self):
        sent, waiting = self.queue(), self.queue()
        services.send_delivery(sent)
        long_ago = timezone.now() - timedelta(days=91)
        Delivery.objects.update(updated_at=long_ago)
        services.forget_old_deliveries()
        self.assertEqual(list(Delivery.objects.all()), [waiting])

    def test_branch_of_a_message(self):
        branch = make_branch()
        for user in (
            make_member(branch).user,
            make_trainer(branch).user,
            make_user("FRONT_DESK", home_branch=branch),
        ):
            self.assertEqual(self.queue(user=user).branch, branch)
        self.assertEqual(self.queue(branch=branch).branch, branch)
        self.assertIsNone(self.queue(user=make_user("TRAINER")).branch)

    def test_staff_send_again_or_put_aside(self):
        branch = make_branch()
        manager = make_user("BRANCH_MANAGER", home_branch=branch)
        mine = self.give_up(self.queue(user=make_member(branch).user))
        other = self.give_up(self.queue(address="else@example.com"))
        self.client.force_login(manager)
        page = self.client.get(PAGE)
        self.assertContains(page, "SMTPServerDisconnected: no answer")
        self.assertNotContains(page, "else@example.com")
        dashboard = self.client.get(reverse("administration:dashboard"))
        self.assertContains(dashboard, "1 email or text could not be sent")
        self.assertEqual(self.client.post(PAGE, {"pk": other.pk}).status_code, 404)
        self.client.post(PAGE, {"pk": mine.pk})
        self.assertEqual(len(mail.outbox), 1)
        self.client.force_login(make_user("ADMIN"))
        with (
            patch(SEND, side_effect=OSError),
            self.assertLogs("apps.notifications.services", "ERROR"),
        ):
            answer = self.client.post(PAGE, {"pk": other.pk}, follow=True)
        self.assertContains(answer, "tries again by itself")
        other.refresh_from_db()
        self.give_up(other)
        self.client.post(PAGE, {"pk": other.pk, "action": "close"})
        other.refresh_from_db()
        self.assertEqual(other.status, "SKIPPED")
        self.client.force_login(make_user("FRONT_DESK", home_branch=branch))
        self.assertEqual(self.client.get(PAGE).status_code, 403)

    def test_data_admin_hides_the_text(self):
        delivery = self.queue(body="secret link", html="secret link")
        Delivery.objects.update(attachments=[["a", b64encode(b"x").decode(), "b/c"]])
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        page = reverse("admin:notifications_delivery_change", args=[delivery.pk])
        self.assertNotContains(self.client.get(page), "secret link")
