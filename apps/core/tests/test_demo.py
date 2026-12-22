import tempfile

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.billing.models import Payment


class DemoDataTests(TestCase):
    def load(self):
        with open(self.output, "w", encoding="utf-8") as output:
            call_command("seed_demo", password="Strong#Pass123", stdout=output)

    def test_loads_twice_without_doubles(self):
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
            override_settings(DEBUG=True, PRIVATE_MEDIA_ROOT=folder, MEDIA_ROOT=folder),
        ):
            self.output = f"{folder}/output.txt"
            self.load()
            before = User.objects.count(), Payment.objects.count()
            self.assertGreater(before[1], 0)
            self.load()
            self.assertEqual((User.objects.count(), Payment.objects.count()), before)
        member = User.objects.get(email="member@example.com")
        self.assertTrue(member.check_password("Strong#Pass123"))

    def test_refuses_on_a_live_site(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo")
