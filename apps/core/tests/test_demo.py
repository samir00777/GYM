import tempfile

from django.apps import apps
from django.contrib import admin
from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.billing.models import Payment


def our_models():
    return [m for m in apps.get_models() if m.__module__.startswith("apps.")]


class DemoDataTests(TestCase):
    """The demo gym fills almost every table, so it is also used to try all of them."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        settings = override_settings(
            DEBUG=True, PRIVATE_MEDIA_ROOT=folder.name, MEDIA_ROOT=folder.name
        )
        settings.enable()
        cls.addClassCleanup(settings.disable)
        cls.output = f"{folder.name}/output.txt"
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.load()

    @classmethod
    def load(cls):
        with open(cls.output, "w", encoding="utf-8") as output:
            call_command("seed_demo", password="Strong#Pass123", stdout=output)

    def test_loads_twice_without_doubles(self):
        before = User.objects.count(), Payment.objects.count()
        self.assertGreater(before[1], 0)
        self.load()
        self.assertEqual((User.objects.count(), Payment.objects.count()), before)
        member = User.objects.get(email="member@example.com")
        self.assertTrue(member.check_password("Strong#Pass123"))

    def test_sample_trainers_have_a_photo_that_is_marked(self):
        trainers = User.objects.filter(role=User.Role.TRAINER)
        self.assertEqual({t.has_sample_photo() for t in trainers}, {True})
        page = self.client.get(reverse("trainers:list"))
        self.assertContains(page, "Example photo", count=trainers.count())
        coach, other = trainers[:2]
        coach.avatar = "avatars/me.jpg"
        coach.save()
        name, storage = other.avatar.name, other.avatar.storage
        self.load()
        other.refresh_from_db()
        self.assertEqual(other.avatar.name, name)
        storage.delete(name)
        storage.save(name, ContentFile(b"an older example"))
        self.load()
        other.refresh_from_db()
        self.assertTrue(other.has_sample_photo())
        self.assertGreater(other.avatar.size, 1000)
        coach.refresh_from_db()
        self.assertEqual(coach.avatar.name, "avatars/me.jpg")
        page = self.client.get(coach.trainer_profile.get_absolute_url())
        self.assertContains(page, "/avatars/me.jpg")
        self.assertNotContains(page, "Example photo")

    def test_every_record_has_a_readable_name(self):
        for model in our_models():
            with self.subTest(model=model.__name__):
                for record in model._default_manager.all()[:5]:
                    name = str(record)
                    self.assertTrue(name.strip())
                    self.assertNotIn(" object (", name)
                    self.assertNotIn("None", name)

    def test_admin_site_opens_every_list_and_record(self):
        boss = User.objects.create_superuser("root@example.com", "Strong#Pass123")
        self.client.force_login(boss)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        request = RequestFactory().get("/")
        request.user = boss
        for model, page in admin.site._registry.items():
            base = f"admin:{model._meta.app_label}_{model._meta.model_name}"
            urls = [reverse(f"{base}_changelist")]
            if page.search_fields:
                urls.append(f"{urls[0]}?q=a+1")
            record = model._default_manager.first()
            if record:
                urls.append(reverse(f"{base}_change", args=[record.pk]))
            for url in urls:
                with self.subTest(url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)
            if page.has_add_permission(request):
                with self.subTest(add=base):
                    answer = self.client.get(reverse(f"{base}_add"))
                    self.assertEqual(answer.status_code, 200)

    def test_a_field_that_can_be_emptied_may_stay_empty_in_a_form(self):
        """Otherwise a record cannot be edited any more once that person is deleted."""
        for model in our_models():
            for field in model._meta.concrete_fields:
                if field.null and field.editable:
                    self.assertTrue(field.blank, f"{model.__name__}.{field.name}")

    def test_every_model_is_in_the_admin_site(self):
        missing = {m.__name__ for m in our_models()} - {
            m.__name__ for m in admin.site._registry
        }
        self.assertEqual(missing, set())


class LiveSiteTests(TestCase):
    def test_refuses_on_a_live_site(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo")
