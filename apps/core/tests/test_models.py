from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.core.models import Branch, SiteSetting
from apps.core.testing import make_branch
from apps.core.utils import (
    clean_indian_phone,
    format_inr,
    generate_unique_slug,
    validate_document,
    validate_image,
    whatsapp_link,
)


class CoreModelTests(TestCase):
    def test_all_25_apps_installed(self):
        self.assertEqual(len(settings.GAINZFIT_APPS), 25)
        for name in settings.GAINZFIT_APPS:
            self.assertTrue(apps.is_installed(f"apps.{name}"), name)

    def test_database_is_sqlite_or_postgres(self):
        engine = settings.DATABASES["default"]["ENGINE"].rpartition(".")[2]
        self.assertIn(engine, ("sqlite3", "postgresql"))

    def test_custom_user_model(self):
        self.assertEqual(get_user_model()._meta.label, "accounts.User")

    def test_new_user_is_member_by_default(self):
        user = get_user_model().objects.create_user(
            email="asha@example.com", password="Strong#Pass123"
        )
        self.assertEqual(user.role, "MEMBER")

    def test_site_setting_has_one_row(self):
        SiteSetting.load()
        SiteSetting(gym_name="Second").save()
        self.assertEqual(SiteSetting.objects.count(), 1)
        self.assertEqual(SiteSetting.load().gym_name, "Second")

    def test_branch_opening_hours(self):
        branch = make_branch(is_24x7=False, opening_hours={"0": ["05:00", "23:00"]})
        india = ZoneInfo("Asia/Kolkata")
        for moment, expected in [
            (datetime(2026, 12, 21, 4, 59, tzinfo=india), False),
            (datetime(2026, 12, 21, 5, 0, tzinfo=india), True),
            (datetime(2026, 12, 21, 23, 0, tzinfo=india), False),
            (datetime(2026, 12, 22, 12, 0, tzinfo=india), False),
        ]:
            with patch("django.utils.timezone.now", return_value=moment):
                self.assertEqual(branch.is_open_now(), expected, moment)

    def test_occupancy_never_passes_100(self):
        branch = make_branch(capacity=2)
        self.assertEqual(branch.occupancy_percent(), 0)
        for _ in range(3):
            branch.checkins.create(method="MANUAL")
        self.assertEqual(branch.occupancy_percent(), 100)

    def test_unique_slugs(self):
        make_branch(slug="hsr-layout")
        self.assertEqual(generate_unique_slug(Branch, "HSR Layout"), "hsr-layout-2")
        self.assertEqual(generate_unique_slug(Branch, "!!!"), "item")

    def test_rupees_and_phone_numbers(self):
        self.assertEqual(format_inr("1234567.5"), "₹12,34,567.50")
        self.assertEqual(format_inr(999), "₹999")
        self.assertEqual(format_inr(-100000), "-₹1,00,000")
        self.assertEqual(clean_indian_phone("+91 98765-43210"), "9876543210")
        self.assertRaises(ValidationError, clean_indian_phone, "12345")
        self.assertEqual(
            whatsapp_link("9876543210", "a b"), "https://wa.me/919876543210?text=a%20b"
        )

    def test_upload_checks_look_at_content(self):
        fake = SimpleUploadedFile("photo.png", b"<script>", content_type="image/png")
        self.assertRaises(ValidationError, validate_image, fake)
        self.assertRaises(
            ValidationError,
            validate_document,
            SimpleUploadedFile("cv.pdf", b"MZ program"),
        )
        self.assertTrue(validate_document(SimpleUploadedFile("cv.pdf", b"%PDF-1.7")))
