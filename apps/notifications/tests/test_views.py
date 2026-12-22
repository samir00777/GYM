from datetime import time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.administration.models import Announcement
from apps.core.testing import make_branch, make_member, make_user
from apps.notifications.models import NotificationPreference
from apps.notifications.services import notify


class NotificationsViewTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_login_is_needed(self):
        self.client.logout()
        for name in ("list", "bell", "preferences"):
            url = reverse(f"notifications:{name}")
            self.assertRedirects(
                self.client.get(url),
                f"{reverse('accounts:login')}?next={url}",
                fetch_redirect_response=False,
            )
        response = self.client.get(
            reverse("notifications:bell"), headers={"HX-Request": "true"}
        )
        self.assertEqual(response.status_code, 204)

    def test_list_without_messages(self):
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "No messages here yet.")

    def test_list_shows_only_my_messages_and_filters(self):
        notify(self.user, "Class booked", "Yoga", "/classes/", "BOOKING")
        notify(self.user, "Order ready", category="STORE")
        notify(make_user(), "Private news")
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "Class booked")
        self.assertNotContains(response, "Private news")
        response = self.client.get(
            reverse("notifications:list"), {"category": "BOOKING"}
        )
        self.assertNotContains(response, "Order ready")

    def test_list_is_split_in_pages(self):
        for number in range(13):
            notify(self.user, f"Message {number}")
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(len(response.context["notifications"]), 12)
        self.assertContains(response, "Page 1 of 2")

    def test_announcements_for_my_role_and_branch(self):
        member = make_member()
        now = timezone.now()
        for title, branch, audience in (
            ("Pool closed", member.branch, "MEMBERS"),
            ("Other branch", make_branch(), "ALL"),
            ("Staff meeting", None, "STAFF"),
        ):
            Announcement.objects.create(
                title=title,
                body="Text",
                branch=branch,
                audience=audience,
                starts_at=now - timedelta(hours=1),
                ends_at=now + timedelta(days=1),
            )
        self.client.force_login(member.user)
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "Pool closed")
        self.assertNotContains(response, "Other branch")
        self.assertNotContains(response, "Staff meeting")

    def test_mark_all_read(self):
        notify(self.user, "One")
        other = notify(make_user(), "Two")
        self.assertEqual(
            self.client.get(reverse("notifications:read_all")).status_code, 405
        )
        self.client.post(reverse("notifications:read_all"))
        self.assertFalse(self.user.notifications.filter(is_read=False).exists())
        other.refresh_from_db()
        self.assertFalse(other.is_read)

    def test_open_one_message(self):
        url = reverse("notifications:read_all")
        inside = notify(self.user, "One", link=reverse("notifications:preferences"))
        outside = notify(self.user, "Two", link="https://evil.example/")
        response = self.client.post(url, {"pk": inside.pk})
        self.assertRedirects(response, reverse("notifications:preferences"))
        response = self.client.post(url, {"pk": outside.pk})
        self.assertRedirects(response, reverse("notifications:list"))
        foreign = notify(make_user(), "Three")
        self.assertEqual(self.client.post(url, {"pk": foreign.pk}).status_code, 404)
        self.assertEqual(self.client.post(url, {"pk": "x"}).status_code, 404)

    def test_bell_shows_the_unread_count(self):
        url = reverse("notifications:bell")
        self.assertNotContains(self.client.get(url), "gf-count")
        notify(self.user, "One")
        self.assertContains(self.client.get(url), '<span class="gf-count">1</span>')

    def test_preferences_are_saved(self):
        self.user.phone = "9876543210"
        self.user.save()
        url = reverse("notifications:preferences")
        self.assertContains(self.client.get(url), "Quiet hours start")
        response = self.client.post(
            url, {"sms_on": "on", "quiet_start": "22:00", "quiet_end": "07:00"}
        )
        self.assertRedirects(response, url)
        preference = NotificationPreference.objects.get(user=self.user)
        self.assertTrue(preference.sms_on)
        self.assertFalse(preference.email_on)
        self.assertEqual(preference.quiet_end, time(7))

    def test_preferences_refuse_bad_input(self):
        url = reverse("notifications:preferences")
        response = self.client.post(url, {"sms_on": "on"})
        self.assertContains(response, "Add your phone number")
        response = self.client.post(url, {"quiet_start": "22:00"})
        self.assertFormError(
            response.context["form"],
            "quiet_end",
            "Fill in both times, or leave both empty.",
        )
        response = self.client.post(url, {"quiet_start": "22:00", "quiet_end": "22:00"})
        self.assertContains(response, "differs from the start")
