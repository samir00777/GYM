from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.core.testing import make_member, make_trainer, make_user
from apps.exercises.models import Exercise
from apps.exercises.services import load_library
from apps.progress import demo
from apps.progress.models import HabitLog, ProgressPhoto
from apps.progress.services import add_default_habits, load_strength_standards
from apps.workouts.tests.test_models import add_set, make_session

from .test_models import csv_file

HTMX = {"HX-Request": "true"}


def picture(name="me.png"):
    buffer = BytesIO()
    Image.new("RGB", (8, 10), "#334455").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class ProgressViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_library()
        cls.member = make_member()
        cls.today = timezone.localdate()

    def setUp(self):
        self.client.force_login(self.member.user)
        # Photos go to memory, never to the project's private folder.
        storage = InMemoryStorage(base_url="/private-media/")
        field = ProgressPhoto._meta.get_field("image")
        patcher = patch.object(field, "storage", storage)
        patcher.start()
        self.addCleanup(patcher.stop)

    def url(self, name):
        return reverse(f"progress:{name}")

    def add_photo(self, member=None, days_ago=0, pose="FRONT"):
        return ProgressPhoto.objects.create(
            member=member or self.member,
            image=picture(),
            pose=pose,
            date=self.today - timedelta(days=days_ago),
        )

    def test_every_page_renders_empty_and_needs_a_member(self):
        pages = {
            "dashboard": "No measurements yet",
            "measurement_create": "Add measurements",
            "photo_upload": "Add a progress photo",
            "photo_compare": "No photos yet",
            "habits": "No habits yet",
            "strength": "Add your weight first",
            "wearable_import": "What the file needs",
            "recap": "No workouts or visits",
        }
        for name, text in pages.items():
            self.assertContains(self.client.get(self.url(name)), text)
        self.client.force_login(make_user("ADMIN"))
        for name in pages:
            self.assertEqual(self.client.get(self.url(name)).status_code, 403)
        self.client.logout()
        for name in pages:
            url = self.url(name)
            self.assertRedirects(
                self.client.get(url), f"{reverse('accounts:login')}?next={url}"
            )

    def test_measurements_are_saved_and_charted(self):
        url = self.url("measurement_create")
        response = self.client.post(url, {"date": self.today})
        self.assertContains(response, "Fill in at least one measurement")
        tomorrow = self.today + timedelta(days=1)
        for data in (
            {"date": tomorrow, "weight_kg": 70},
            {"date": self.today, "weight_kg": 5},
            {"date": "", "weight_kg": 70},
        ):
            self.assertTrue(self.client.post(url, data).context["form"].errors)
        for ago, weight in ((8, "71.5"), (0, "70")):
            day = self.today - timedelta(days=ago)
            data = {"date": day, "weight_kg": weight, "waist_cm": "82"}
            self.assertRedirects(self.client.post(url, data), self.url("dashboard"))
        response = self.client.get(self.url("dashboard"), {"days": 30})
        self.assertEqual(
            [row["value"] for row in response.context["chart_data"]["weight"]],
            [71.5, 70.0],
        )
        self.assertContains(response, 'data-chart="waist-data"')
        self.assertContains(response, "-1.5")
        response = self.client.get(self.url("dashboard"), {"days": "x"})
        self.assertEqual(response.context["days"], 90)

    def test_photo_upload_checks_the_file(self):
        url = self.url("photo_upload")
        fake = SimpleUploadedFile("me.png", b"not a picture", "image/png")
        response = self.client.post(
            url, {"image": fake, "pose": "FRONT", "date": self.today}
        )
        self.assertIn("image", response.context["form"].errors)
        response = self.client.post(
            url, {"image": picture(), "pose": "SIDE", "date": self.today}
        )
        self.assertRedirects(response, self.url("photo_compare"))
        photo = self.member.progress_photos.get()
        self.assertEqual(photo.pose, "SIDE")
        self.assertContains(self.client.get(self.url("photo_compare")), photo.image.url)

    def test_photo_compare(self):
        old, mid, new = (self.add_photo(days_ago=ago) for ago in (60, 30, 0))
        foreign = self.add_photo(member=make_member(), days_ago=5)
        url = self.url("photo_compare")
        context = self.client.get(url).context
        self.assertEqual((context["before"], context["after"]), (old, new))
        context = self.client.get(
            url, {"pose": "FRONT", "before": mid.pk, "after": foreign.pk}
        ).context
        self.assertEqual((context["before"], context["after"]), (mid, new))
        self.assertNotIn(foreign, context["photos"])
        self.assertContains(
            self.client.get(url, {"pose": "BACK"}), "No photos in this pose yet"
        )

    def test_photos_open_for_the_assigned_trainer_only(self):
        self.add_photo()
        self.add_photo(days_ago=20)
        trainer = make_trainer()
        self.client.force_login(trainer.user)
        url = self.url("photo_compare")
        for query in ({}, {"member": self.member.pk}, {"member": "x"}):
            self.assertEqual(self.client.get(url, query).status_code, 404)
        trainer.client_assignments.create(member=self.member)
        response = self.client.get(url, {"member": self.member.pk})
        self.assertContains(response, "gf-before-after")
        self.assertNotContains(response, "Delete this photo")
        photo = self.member.progress_photos.first()
        response = self.client.post(url, {"delete_photo": photo.pk})
        self.assertEqual(response.status_code, 404)

    def test_photo_delete_removes_the_file(self):
        photo = self.add_photo()
        foreign = self.add_photo(member=make_member())
        storage, name = photo.image.storage, photo.image.name
        url = self.url("photo_compare")
        response = self.client.post(url, {"delete_photo": foreign.pk})
        self.assertEqual(response.status_code, 404)
        with self.captureOnCommitCallbacks(execute=True):
            answer = self.client.post(url, {"delete_photo": photo.pk})
            self.assertTrue(storage.exists(name), "The file goes last.")
        self.assertRedirects(answer, url)
        self.assertFalse(storage.exists(name))
        self.assertFalse(self.member.progress_photos.exists())

    def test_habits_can_be_added_ticked_and_removed(self):
        url = self.url("habits")
        self.client.post(url, {"action": "defaults"})
        self.assertEqual(self.member.habits.count(), 3)
        response = self.client.post(
            url, {"action": "add", "name": "steps", "target": 1, "unit": "x"}
        )
        self.assertContains(response, "already track a habit")
        self.client.post(
            url, {"action": "add", "name": "Stretch", "target": 10, "unit": "minutes"}
        )
        habit = self.member.habits.get(name="Stretch")
        tick = {"action": "tick", "habit": habit.pk}
        response = self.client.post(url, tick, headers=HTMX)
        self.assertContains(response, 'aria-pressed="true"')
        self.assertNotContains(response, "<html")
        self.assertTrue(habit.logs.get().is_met())
        self.client.post(url, tick, headers=HTMX)
        self.assertFalse(habit.logs.get().is_met())
        self.assertContains(self.client.get(url), "Stretch")
        self.client.post(url, {"action": "remove", "habit": habit.pk})
        self.assertFalse(self.member.habits.filter(name="Stretch").exists())

    def test_habit_values_are_checked_and_private(self):
        url = self.url("habits")
        add_default_habits(self.member)
        water = self.member.habits.get(name="Water")
        data = {"action": "log", "habit": water.pk}
        for bad in ("-1", "", "lots", "9999999"):
            response = self.client.post(url, {**data, "value": bad}, headers=HTMX)
            self.assertContains(response, "errorlist")
        self.assertFalse(HabitLog.objects.exists())
        self.client.post(url, {**data, "value": "6.5"})
        self.assertEqual(float(water.logs.get().value), 6.5)
        self.client.force_login(make_member().user)
        self.assertEqual(self.client.post(url, data).status_code, 404)

    def test_strength_page(self):
        url = self.url("strength")
        self.member.weight_kg = 80
        self.member.save()
        self.assertContains(self.client.get(url), "Pick a table")
        self.assertContains(
            self.client.get(url, {"table": "M"}), "have not been set up"
        )
        load_strength_standards()
        response = self.client.get(url, {"table": "M"})
        self.assertContains(response, "approximate guides")
        self.assertEqual(len(response.context["lifts"]), 4)
        bench = Exercise.objects.get(slug="barbell-bench-press")
        add_set(make_session(self.member), bench, 80, 5)
        self.member.user.gender = "M"
        self.member.user.save()
        self.assertContains(self.client.get(url), "Intermediate")

    def test_import(self):
        url = self.url("wearable_import")
        response = self.client.post(url, {"csv_file": csv_file("a,b\n", "data.txt")})
        self.assertContains(response, "ends in .csv")
        response = self.client.post(url, {"csv_file": csv_file("a,b\n1,2\n")})
        self.assertContains(response, "needs a Date column")
        response = self.client.post(url, {"csv_file": csv_file("Date,Steps\nx,2\n")})
        self.assertContains(response, "No row had both")
        text = f"Date,Steps\n{self.today},9000\nx,1\n"
        response = self.client.post(url, {"csv_file": csv_file(text)}, follow=True)
        self.assertContains(response, "Imported 1 days")
        self.assertContains(response, "Skipped rows 3")

    def test_recap_card(self):
        session = make_session(self.member)
        bench = Exercise.objects.get(slug="barbell-bench-press")
        add_set(session, bench, 100, 10)
        add_set(session, bench, 105, 10)
        month = timezone.localdate(session.started_at)
        url = self.url("recap")
        response = self.client.get(url, {"month": f"{month:%Y-%m}"})
        self.assertContains(response, 'id="recap-download"')
        self.assertContains(response, "2,050 kg")
        stats = response.context["card"]["stats"]
        self.assertEqual([stat["value"] for stat in stats], ["1", "2,050", "1", "1"])
        for wrong in ("2999-01", "x"):
            context = self.client.get(url, {"month": wrong}).context
            self.assertEqual(context["recap"]["month"], self.today.replace(day=1))
        response = self.client.get(url, {"month": "2025-01"})
        self.assertContains(response, "?month=2024-12")
        self.assertContains(response, "?month=2025-02")

    def test_admin_never_shows_photos(self):
        photo = self.add_photo()
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        for model in (
            "bodymeasurement",
            "progressphoto",
            "habit",
            "habitlog",
            "strengthstandard",
        ):
            url = reverse(f"admin:progress_{model}_changelist")
            response = self.client.get(url, {"q": "a"})
            self.assertEqual(response.status_code, 200)
        change = reverse("admin:progress_progressphoto_change", args=[photo.pk])
        self.assertNotContains(self.client.get(change), photo.image.name)

    def test_demo_loads_twice(self):
        ctx = SimpleNamespace(members=[self.member, *(make_member() for _ in range(7))])
        demo.load(ctx)
        counts = (HabitLog.objects.count(), self.member.measurements.count())
        demo.load(ctx)
        self.assertEqual(
            counts, (HabitLog.objects.count(), self.member.measurements.count())
        )
        self.assertEqual(self.member.progress_photos.count(), 3)
        response = self.client.get(self.url("dashboard"))
        self.assertContains(response, 'data-chart="weight-data"')
        self.assertContains(response, 'data-chart="fat-data"')
