import os
from io import StringIO
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.billing.models import MembershipPlan, Payment
from apps.core.models import Branch, StoredFile, private_storage
from apps.core.storage import DatabaseStorage
from apps.core.views import DAILY_JOBS, stored_media_view


class DatabaseStorageTests(TestCase):
    def test_keeps_a_file(self):
        storage = DatabaseStorage()
        name = storage.save("blog/a b.png", ContentFile(b"picture"))
        self.assertEqual(storage.open(name).read(), b"picture")
        self.assertEqual(storage.size(name), 7)
        self.assertEqual(storage.url("x/a b.png"), "/media/x/a%20b.png")
        self.assertNotEqual(storage.save(name, ContentFile(b"other")), name)
        storage.delete(name)
        self.assertFalse(storage.exists(name))
        for action in (storage.open, storage.size):
            with self.assertRaises(FileNotFoundError):
                action(name)

    @override_settings(FILES_IN_DATABASE=True)
    def test_private_files_never_open_at_the_public_address(self):
        storage = private_storage()
        name = storage.save("progress/me.jpg", ContentFile(b"private"))
        self.assertEqual(storage.url(name), "/private-media/progress/me.jpg")
        self.assertFalse(DatabaseStorage().exists(name))
        from django.http import Http404

        with self.assertRaises(Http404):
            stored_media_view(self.client.get("/").wsgi_request, name)

    def test_public_view_shows_a_picture(self):
        name = DatabaseStorage().save("avatars/a.png", ContentFile(b"picture"))
        answer = stored_media_view(self.client.get("/").wsgi_request, name)
        self.assertEqual(b"".join(answer.streaming_content), b"picture")
        self.assertEqual(answer["Content-Type"], "image/png")

    def test_admin_shows_no_content_and_no_buttons(self):
        DatabaseStorage("private").save("progress/me.jpg", ContentFile(b"secret-photo"))
        boss = User.objects.create_superuser("root@example.com", "Strong#Pass123")
        self.client.force_login(boss)
        row = StoredFile.objects.get()
        page = self.client.get(reverse("admin:core_storedfile_change", args=[row.pk]))
        self.assertContains(page, "progress/me.jpg")
        self.assertNotContains(page, "secret-photo")


class DailyJobsTests(TestCase):
    url = "/cron/daily/"

    def test_closed_without_the_secret(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)
        with override_settings(CRON_SECRET="right"):
            for sent in ("", "Bearer wrong", "Bearer "):
                answer = self.client.get(self.url, headers={"Authorization": sent})
                self.assertEqual(answer.status_code, 404)

    @override_settings(CRON_SECRET="right")
    def test_runs_all_jobs_for_real(self):
        answer = self.client.get(self.url, headers={"Authorization": "Bearer right"})
        self.assertEqual((answer.status_code, answer.json()), (200, {"failed": []}))

    @override_settings(CRON_SECRET="right")
    def test_one_failed_job_stops_no_other(self):
        done = []

        def run(job):
            done.append(job)
            if job == DAILY_JOBS[0]:
                raise ValueError("no answer")

        with patch("apps.core.views.call_command", run), self.assertLogs("apps.core"):
            answer = self.client.get(
                self.url, headers={"Authorization": "Bearer right"}
            )
        self.assertEqual(done, DAILY_JOBS)
        self.assertEqual(answer.status_code, 500)
        self.assertEqual(answer.json(), {"failed": [DAILY_JOBS[0]]})


class PrepareHostTests(TestCase):
    first = {
        "FIRST_ADMIN_EMAIL": "owner@gym.test",
        "FIRST_ADMIN_PASSWORD": "Strong#Pass123",
        "STARTER_CONTENT": "True",
    }

    def run_it(self, **values):
        with patch.dict(os.environ, values):
            call_command("prepare_host", stdout=StringIO())

    def test_needs_an_admin(self):
        with self.assertRaisesMessage(CommandError, "FIRST_ADMIN_EMAIL"):
            self.run_it()

    @override_settings(DEBUG=False)
    def test_fills_an_empty_site_once_and_leaves_no_sample_people(self):
        with (
            self.assertNoLogs("django", "ERROR"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.run_it(**self.first)
        self.assertTrue(Branch.objects.exists())
        self.assertTrue(MembershipPlan.objects.exists())
        self.assertFalse(Payment.objects.exists())
        roles = set(
            User.objects.filter(email__endswith="@example.com").values_list(
                "role", flat=True
            )
        )
        self.assertEqual(roles, {User.Role.TRAINER})
        self.assertTrue(
            self.client.login(username="owner@gym.test", password="Strong#Pass123")
        )
        before = Branch.objects.count(), User.objects.count()
        Branch.objects.filter(pk=Branch.objects.first().pk).update(name="My own name")
        self.run_it(**self.first)
        self.assertEqual((Branch.objects.count(), User.objects.count()), before)
        self.assertTrue(Branch.objects.filter(name="My own name").exists())

    def test_members_are_deleted_only_when_asked_twice(self):
        User.objects.create_superuser("owner@gym.test", "Strong#Pass123")
        User.objects.create_user("old@gym.test", "Strong#Pass123", role="MEMBER")
        before = {"CLEAR_MEMBERS_BEFORE": timezone.now().isoformat()}
        self.run_it()
        self.run_it(**before)
        self.assertEqual(User.objects.count(), 2)
        self.run_it(**before, CLEAR_MEMBERS_SURE="yes")
        self.assertEqual(User.objects.get().email, "owner@gym.test")

    def test_adds_one_more_admin_once(self):
        User.objects.create_superuser("owner@gym.test", "Strong#Pass123")
        member = User.objects.create_user("old@gym.test", "Strong#Pass123")
        for email in ("new@gym.test", "Old@gym.test"):
            asked = {"ADD_ADMIN_EMAIL": email, "ADD_ADMIN_PASSWORD": "First#Pass123"}
            self.run_it(**asked)
            user = User.objects.get(email=email.lower())
            self.assertTrue(user.is_superuser and user.is_staff)
            self.assertTrue(user.is_email_verified)
            self.assertEqual(user.role, User.Role.ADMIN)
            self.assertTrue(user.check_password("First#Pass123"))
            user.set_password("Own#Pass456")
            user.save()
            self.run_it(**asked)
            user.refresh_from_db()
            self.assertTrue(user.check_password("Own#Pass456"))
        self.assertEqual(user.pk, member.pk)
        self.assertEqual(User.objects.count(), 3)
