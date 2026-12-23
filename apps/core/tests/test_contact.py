"""B8: messages from the contact page reach the staff and stay until they are answered."""

from datetime import datetime, timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import ContactMessage
from apps.core.services import notify_contact_message
from apps.core.testing import make_branch, make_member, make_user
from apps.core.utils import working_hours
from apps.notifications.models import Notification

INBOX = "/staff/messages/"


def moment(*parts):
    return timezone.make_aware(datetime(2026, 12, *parts))


class WorkingHoursTests(SimpleTestCase):
    def test_nights_and_sundays_do_not_count(self):
        # 19 December 2026 is a Saturday.
        for start, end, hours in (
            ((18, 10), (18, 12, 30), 2.5),
            ((18, 17), (19, 10), 2),
            ((19, 17), (21, 10), 2),
            ((20, 8), (20, 20), 0),
            ((18, 20), (18, 23), 0),
            ((18, 12), (18, 10), 0),
        ):
            self.assertEqual(working_hours(moment(*start), moment(*end)), hours, start)


class ContactInboxTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.stranger = make_user("BRANCH_MANAGER", home_branch=make_branch())
        self.admin = make_user("ADMIN")

    def write(self, **fields):
        values = {"name": "Asha", "email": "asha@example.com", "message": "Hi there"}
        return ContactMessage.objects.create(**{**values, **fields})

    def told(self, message):
        Notification.objects.all().delete()
        notify_contact_message(message)
        return {n.user for n in Notification.objects.select_related("user")}

    def test_b8_the_right_people_hear_about_a_message(self):
        team = {self.desk, self.manager}
        self.assertEqual(self.told(self.write(branch=self.branch)), team)
        complaint = self.write(branch=self.branch, topic="COMPLAINT")
        self.assertEqual(self.told(complaint), {*team, self.admin})
        self.assertEqual(self.told(self.write()), {self.admin})
        self.assertEqual(self.told(self.write(branch=make_branch())), {self.admin})
        link = Notification.objects.get().link
        self.assertTrue(link.startswith(f"{INBOX}#MSG-"))

    def test_who_may_read_what(self):
        self.write(branch=self.branch, message="For the branch")
        self.write(message="For the head office")
        for user, branch_text, office_text in (
            (self.desk, True, False),
            (self.manager, True, False),
            (self.stranger, False, False),
            (make_user("FRONT_DESK", home_branch=None), False, False),
            (self.admin, True, True),
        ):
            self.client.force_login(user)
            page = self.client.get(INBOX).content.decode()
            self.assertEqual("For the branch" in page, branch_text, user.role)
            self.assertEqual("For the head office" in page, office_text, user.role)
        self.client.force_login(make_member(self.branch).user)
        self.assertEqual(self.client.get(INBOX).status_code, 403)

    def test_take_answer_and_open_again(self):
        message = self.write(branch=self.branch, phone="9876543210")
        self.client.force_login(self.desk)

        def press(action, pk=message.pk):
            answer = self.client.post(INBOX, {"pk": pk, "action": action})
            message.refresh_from_db()
            return answer.status_code

        self.assertEqual(press("take"), 302)
        self.assertEqual(message.assigned_to, self.desk)
        self.assertContains(self.client.get(INBOX), "You answer this one.")
        self.assertEqual(press("answered"), 302)
        self.assertTrue(message.is_resolved and message.answered_at)
        self.assertNotContains(self.client.get(INBOX), "Hi there")
        self.assertContains(self.client.get(INBOX, {"show": "answered"}), "Hi there")
        self.assertEqual(press("open"), 302)
        self.assertIsNone(message.answered_at)
        self.assertEqual((press("other"), press("take", "x")), (400, 404))
        self.client.force_login(self.stranger)
        self.assertEqual(press("answered"), 404)

    def test_dashboard_shows_what_waits(self):
        page = reverse("administration:dashboard")
        self.client.force_login(self.desk)
        self.assertNotContains(self.client.get(page), "Needs you now")
        message = self.write(branch=self.branch)
        self.assertContains(self.client.get(page), "1 contact message to answer")
        ContactMessage.objects.update(created_at=timezone.now() - timedelta(days=4))
        message.refresh_from_db()
        self.assertTrue(message.is_late)
        self.assertContains(self.client.get(page), "1 for more than 8 working hours")
        self.assertContains(self.client.get(INBOX), "Waits for more than 8")
