"""Visitor addresses, limits, start-up checks, the log and versioned files."""

import json
import logging
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core import checks, logs, ratelimit
from apps.core.forms import form_stamp
from apps.core.models import SiteSetting
from apps.core.utils import address_key, client_ip
from apps.core.views import custom_500


def request_from(address="10.0.0.1", **headers):
    return RequestFactory(headers=headers).get("/", REMOTE_ADDR=address)


class AddressTests(SimpleTestCase):
    def test_without_a_proxy_the_header_is_ignored(self):
        request = request_from("198.51.100.4", **{"X-Forwarded-For": "1.2.3.4"})
        self.assertEqual(client_ip(request), "198.51.100.4")

    def test_only_the_entries_of_our_own_proxies_count(self):
        chain = "6.6.6.6, 203.0.113.9, 10.0.0.7"
        for count, address in ((1, "10.0.0.7"), (2, "203.0.113.9"), (4, "10.0.0.1")):
            with override_settings(TRUSTED_PROXY_COUNT=count):
                request = request_from(**{"X-Forwarded-For": chain})
                self.assertEqual(client_ip(request), address, count)

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_ports_and_nonsense(self):
        for text, address in (
            ("203.0.113.9:4711", "203.0.113.9"),
            ("[2001:db8::1]:443", "2001:db8::1"),
            ("2001:db8::1", "2001:db8::1"),
            ("unknown", "10.0.0.1"),
            ("", "10.0.0.1"),
        ):
            request = request_from(**{"X-Forwarded-For": text})
            self.assertEqual(client_ip(request), address, text)

    @override_settings(CLIENT_IP_HEADER="CF-Connecting-IP")
    def test_header_of_the_host(self):
        request = request_from(**{"CF-Connecting-IP": "203.0.113.9"})
        self.assertEqual(client_ip(request), "203.0.113.9")
        self.assertEqual(client_ip(request_from()), "10.0.0.1")

    def test_one_home_with_ipv6_counts_as_one(self):
        first, second = request_from("2001:db8:1:2::a"), request_from("2001:db8:1:2::b")
        self.assertEqual(address_key(first), address_key(second))
        self.assertNotEqual(address_key(first), address_key(request_from("2001:db8::")))


class LimitTests(TestCase):
    def test_window_opens_again(self):
        counts = [ratelimit.hit("test", "Asha", 3, 600) for _ in range(3)]
        self.assertEqual(counts, [1, 2, 3])
        self.assertAlmostEqual(ratelimit.is_blocked("test", "asha"), 600, delta=2)
        self.assertEqual(ratelimit.is_blocked("test", "ravi"), 0)
        self.assertEqual(ratelimit.is_blocked("other", "asha"), 0)
        later = timezone.now() + timedelta(seconds=601)
        with mock.patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(ratelimit.is_blocked("test", "asha"), 0)
            self.assertEqual(ratelimit.hit("test", "asha", 3, 600), 1)

    def test_block_and_clear(self):
        ratelimit.block("test", "asha", 60)
        self.assertTrue(ratelimit.is_blocked("test", "asha"))
        ratelimit.clear("test", "asha")
        self.assertFalse(ratelimit.is_blocked("test", "asha"))

    def test_words_for_the_wait(self):
        words = [ratelimit.wait_text(seconds) for seconds in (5, 61, 5400, 86400)]
        self.assertEqual(words, ["1 minute", "2 minutes", "2 hours", "24 hours"])

    def test_too_many_requests_get_a_friendly_page(self):
        SiteSetting.objects.update_or_create(pk=1, defaults={"phone": "080 4000 1234"})
        url, data = reverse("core:contact"), {"opened": form_stamp(10)}
        for _ in range(10):
            self.assertEqual(self.client.post(url, data).status_code, 200)
        answer = self.client.post(url, data)
        self.assertContains(answer, "Try again in 60 minutes", status_code=429)
        self.assertContains(answer, "080 4000 1234", status_code=429)
        self.assertAlmostEqual(int(answer["Retry-After"]), 3600, delta=5)
        self.assertEqual(self.client.get(url).status_code, 200)


LIVE = {
    "IS_LIVE": True,
    "SITE_URL": "https://gym.example",
    "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    "PAYMENT_GATEWAY": "razorpay",
    "RAZORPAY_KEY_ID": "id",
    "RAZORPAY_KEY_SECRET": "secret",
    "RAZORPAY_WEBHOOK_SECRET": "hook",
    "SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https"),
    "TRUSTED_PROXY_COUNT": 1,
}


class CheckTests(TestCase):
    def found(self, **changes):
        with override_settings(**{**LIVE, **changes}):
            return [problem.id for problem in checks.check_live_settings(None)]

    def test_live_site_names_what_is_missing(self):
        self.assertEqual(self.found(), [])
        self.assertEqual(self.found(TRUSTED_PROXY_COUNT=0), ["core.W001"])
        self.assertEqual(
            self.found(TRUSTED_PROXY_COUNT=0, CLIENT_IP_HEADER="CF-Connecting-IP"), []
        )
        self.assertEqual(self.found(SITE_URL=""), ["core.E001"])
        self.assertEqual(self.found(RAZORPAY_WEBHOOK_SECRET=""), ["core.E003"])
        console = "django.core.mail.backends.console.EmailBackend"
        self.assertEqual(self.found(EMAIL_BACKEND=console), ["core.E002"])
        self.assertEqual(self.found(IS_LIVE=False, SITE_URL=""), [])

    def test_a_public_demo_only_gets_a_warning_about_email(self):
        console = "django.core.mail.backends.console.EmailBackend"
        with override_settings(
            **{**LIVE, "PAYMENT_GATEWAY": "dummy", "EMAIL_BACKEND": console}
        ):
            (problem,) = checks.check_live_settings(None)
        self.assertFalse(problem.is_serious())

    @override_settings(IS_LIVE=True)
    def test_support_phone(self):
        SiteSetting.objects.update_or_create(pk=1, defaults={"phone": ""})
        problems = checks.check_support_phone(None, databases=["default"])
        self.assertEqual([problem.id for problem in problems], ["core.W002"])
        SiteSetting.objects.update(phone="080 4000 1234")
        self.assertEqual(checks.check_support_phone(None, databases=["default"]), [])
        self.assertEqual(checks.check_support_phone(None), [])


class LogTests(TestCase):
    def line(self, message, *args, **extra):
        record = logging.LogRecord("test", 20, "", 1, message, args, None)
        record.__dict__.update(extra)
        logs.RequestFilter().filter(record)
        return json.loads(logs.JsonFormatter().format(record))

    def test_phone_numbers_are_hidden(self):
        text = self.line("SMS to %s: 3 classes on 24 December", "+91 98765 43210")
        self.assertEqual(text["message"], "SMS to …3210: 3 classes on 24 December")
        for kept in ("Payment 1234567 is paid", "at 2026-12-23 16:12:01,123"):
            self.assertEqual(self.line(kept)["message"], kept)

    def test_each_request_has_a_number(self):
        with self.assertLogs("gainzfit.request", "INFO") as caught:
            answer = self.client.get("/faq/?q=secret")
        record = caught.records[0]
        self.assertEqual(record.status, 200)
        self.assertRegex(answer["X-Request-ID"], "^[0-9a-f]{12}$")
        self.assertNotIn("secret", caught.output[0])
        self.assertIsNone(logs.current_request.get())

    def test_details_are_there_while_a_request_runs(self):
        lines = []

        def view(request):
            lines.append(self.line("hello"))
            return HttpResponse()

        request = RequestFactory().get("/members/?token=abc")
        logs.RequestIdMiddleware(view)(request)
        self.assertEqual(
            (lines[0]["path"], lines[0]["request_id"]), ("/members/", request.id)
        )

    def test_error_page_shows_the_number(self):
        request = RequestFactory().get("/")
        request.id = "abc123def456"
        self.assertContains(custom_500(request), "abc123def456", status_code=500)

    def test_errors_are_written_in_full(self):
        try:
            raise ValueError("broken")
        except ValueError as error:
            record = logging.LogRecord(
                "test", 40, "", 1, "Oh", (), (type(error), error, error.__traceback__)
            )
        line = json.loads(logs.JsonFormatter().format(record))
        self.assertIn("ValueError: broken", line["error"])


class VersionedFileTests(TestCase):
    def test_b10_a_changed_design_file_gets_a_new_name(self):
        """All links in the design files lead to a real file. The live site uses the same
        storage, which also compresses the files. That part is slow and left out here.
        """
        backend = "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
        with (
            tempfile.TemporaryDirectory() as folder,
            override_settings(
                STATIC_ROOT=folder,
                STORAGES={"staticfiles": {"BACKEND": backend}},
            ),
        ):
            call_command("collectstatic", interactive=False, verbosity=0)
            url = staticfiles_storage.url("css/main.css")
            self.assertRegex(url, r"css/main\.[0-9a-f]{12}\.css$")
            self.assertTrue(Path(folder, url.removeprefix("/static/")).is_file())
            worker = self.client.get(reverse("core:service_worker")).content.decode()
            self.assertIn(url, worker)
            self.assertNotIn("gainzfit-v1", worker)
