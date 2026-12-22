from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase


class CoreModelTests(TestCase):
    def test_all_22_apps_installed(self):
        self.assertEqual(len(settings.GAINZFIT_APPS), 22)
        for name in settings.GAINZFIT_APPS:
            self.assertTrue(apps.is_installed(f"apps.{name}"), name)

    def test_database_is_sqlite(self):
        self.assertEqual(
            settings.DATABASES["default"]["ENGINE"], "django.db.backends.sqlite3"
        )

    def test_custom_user_model(self):
        self.assertEqual(get_user_model()._meta.label, "accounts.User")

    def test_new_user_is_member_by_default(self):
        user = get_user_model().objects.create_user(
            email="asha@example.com", password="Strong#Pass123"
        )
        self.assertEqual(user.role, "MEMBER")
