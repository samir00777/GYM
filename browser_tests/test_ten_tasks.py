"""The ten main tasks of the site, done in a real browser on a phone and on a desktop.

Everything is found by its role and name, as a person or a screen reader finds it, never
by a CSS class. So these tests still work after a new design, and they fail when a task
can no longer be done.

They need Playwright and its Chromium browser, see "Test it" in the README. Without them
these tests are skipped.
"""

import os
import re
import tempfile
from datetime import timedelta
from unittest import SkipTest, mock

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core import mail
from django.core.management import call_command
from django.test import override_settings, tag
from django.utils import timezone

from apps.assessments.models import InjuryRecord
from apps.billing.models import Subscription
from apps.classes.models import ClassBooking, ClassSession, WaitlistEntry
from apps.classes.services import book_class
from apps.enquiries.models import TrialPass
from apps.members.models import MemberProfile
from apps.nutrition.models import FoodLog
from apps.training.models import Message
from apps.workouts.models import SetLog

try:
    from playwright.sync_api import Error as BrowserError
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

PASSWORD = "Demo#Walk5521"
WAIT = 10_000  # milliseconds

# A muscle is drawn as two halves with a gap, so its middle is empty. This finds a spot
# on the muscle itself, measured from the top left corner of its box on the screen.
SPOT_ON_SHAPE = """shape => {
  shape.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
  const box = shape.getBoundingClientRect();
  for (const down of [0.5, 0.4, 0.6, 0.3, 0.7])
    for (let across = 0.02; across < 1; across += 0.02) {
      const [x, y] = [box.x + box.width * across, box.y + box.height * down];
      const hit = dx => document.elementFromPoint(x + dx, y)?.closest("[data-muscle]");
      if (hit(-1) === shape && hit(0) === shape && hit(1) === shape)
        return { x: box.width * across, y: box.height * down };
    }
}"""


class TenTasks:
    """The tasks. The two classes at the end run them on a phone and on a desktop."""

    screen = None

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise SkipTest("Playwright is not installed.")
        # Playwright keeps an event loop in this thread, which Django would refuse.
        async_unsafe = mock.patch.dict(os.environ, DJANGO_ALLOW_ASYNC_UNSAFE="true")
        async_unsafe.start()
        cls.addClassCleanup(async_unsafe.stop)
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        try:
            cls.browser = playwright.chromium.launch()
        except BrowserError as error:
            raise SkipTest("Chromium for Playwright is not installed.") from error
        cls.addClassCleanup(cls.browser.close)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        folders = override_settings(
            MEDIA_ROOT=folder.name, PRIVATE_MEDIA_ROOT=folder.name
        )
        folders.enable()
        cls.addClassCleanup(folders.disable)
        super().setUpClass()
        cls.addClassCleanup(
            call_command,
            "flush",
            verbosity=0,
            interactive=False,
            inhibit_post_migrate=0,
        )
        with open(os.path.join(folder.name, "seed.txt"), "w", encoding="utf-8") as out:
            with override_settings(DEBUG=True):  # the demo gym is for development only
                call_command("seed_demo", password=PASSWORD, stdout=out)

    def _fixture_teardown(self):
        """Keep the demo gym for the next task. Each task works with its own records."""

    def setUp(self):
        context = self.browser.new_context(
            viewport=self.screen,
            has_touch=self.screen["width"] < 500,
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            reduced_motion="reduce",
            service_workers="block",
        )
        self.addCleanup(context.close)
        # Maps and fonts from other servers are not part of these tasks.
        context.route(
            lambda url: not url.startswith(self.live_server_url),
            lambda route: route.abort(),
        )
        self.page = context.new_page()
        self.page.set_default_timeout(WAIT)
        self.page.on("dialog", lambda dialog: dialog.accept())
        self.script_errors = []
        self.page.on("pageerror", lambda error: self.script_errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(self.script_errors, []))
        expect.set_options(timeout=WAIT)

    # Small helpers

    @property
    def main(self):
        return self.page.get_by_role("main")

    def open(self, path):
        answer = self.page.goto(self.live_server_url + path)
        self.assertEqual(answer.status, 200, path)

    def press(self, name, role="button", within=None):
        (within or self.main).get_by_role(role, name=name).first.click()

    def fill(self, **fields):
        for label, value in fields.items():
            self.main.get_by_label(label.replace("_", " "), exact=True).fill(value)

    def sees_title(self, title):
        expect(self.main.get_by_role("heading", level=1)).to_have_text(title)

    def log_in(self, email="member@example.com", password=PASSWORD):
        self.open("/accounts/login/")
        self.fill(Email=email, Password=password)
        self.press("Log in")
        expect(self.page).not_to_have_url(re.compile("/login/"))

    def member(self):
        return MemberProfile.objects.get(user__email="member@example.com")

    def no_classes_yet(self):
        """The demo member without the bookings and waitlists of the demo data."""
        member = self.member()
        member.class_bookings.all().delete()
        WaitlistEntry.objects.filter(member=member).delete()
        return member

    # The tasks

    def test_01_find_a_gym(self):
        self.open("/")
        self.open("/branches/")
        self.main.get_by_role("searchbox").fill("Powai")
        self.press("Search")
        expect(self.main.get_by_role("article")).to_have_count(1)
        self.press("Powai", role="link")
        self.sees_title("Powai")
        expect(self.main.get_by_text("Powai, Mumbai").first).to_be_visible()

    def test_02_try_a_free_day(self):
        self.open("/enquiries/trial/")
        self.fill(Name="Meera Joshi", Phone="9811122233", Email="meera@example.com")
        self.main.get_by_label("Branch").select_option(label="Powai")
        day = timezone.localdate() + timedelta(days=1)
        self.main.get_by_label("Day of your visit").fill(day.isoformat())
        self.page.wait_for_timeout(3200)  # Faster than any person is refused.
        self.press("Get my pass")
        self.sees_title("Your pass is ready")
        trial = TrialPass.objects.get(enquiry__email="meera@example.com")
        self.assertEqual(trial.valid_on, day)
        expect(self.main.get_by_text(trial.code)).to_be_visible()

    def test_03_join_and_pay(self):
        email = "nila.rao@example.com"
        self.open("/accounts/signup/")
        self.fill(
            Full_name="Nila Rao",
            Email_address=email,
            Mobile_number="9822233344",
            Date_of_birth="1996-03-14",
            Password=PASSWORD,
            Password_confirmation=PASSWORD,
        )
        self.main.get_by_role("checkbox", name=re.compile("I have read")).check()
        self.press("Create account")
        self.sees_title("Check your email")
        letter = next(letter for letter in mail.outbox if letter.to == [email])
        self.page.goto(re.search(r"http\S+", letter.body).group())
        self.log_in(email)
        self.open("/billing/")
        self.press(re.compile("^Choose "), role="link")
        self.press("Continue to payment")
        self.press(re.compile("^Pay "))
        self.sees_title("Payment received")
        bought = Subscription.objects.get(member__user__email=email)
        self.assertEqual(bought.status, Subscription.Status.ACTIVE)

    def test_04_log_in(self):
        self.open("/accounts/login/")
        self.fill(Email="member@example.com", Password="not the password")
        self.press("Log in")
        expect(self.main.get_by_text("enter a correct email")).to_be_visible()
        self.log_in()
        self.sees_title("Hi, Asha")
        self.press("Show check-in code")
        window = self.page.get_by_role("dialog", name="Check-in code")
        expect(window.get_by_role("img", name="Your check-in code")).to_be_visible()
        self.press("Close", within=window)  # fails when something lies over it
        expect(window).to_be_hidden()

    def test_05_book_a_class_with_a_spot(self):
        self.no_classes_yet()
        self.log_in()
        self.open("/classes/")
        self.press("Next week", role="link")
        self.press("Barbell strength", role="link")
        spot = self.main.get_by_role("radio", disabled=False).last
        chosen = spot.get_attribute("value")
        spot.check(force=True)
        self.press("Book this class")
        expect(
            self.main.get_by_role("button", name=re.compile("Cancel"))
        ).to_be_visible()
        booking = ClassBooking.objects.get(member=self.member())
        self.assertEqual(
            (booking.status, booking.spot_label), (ClassBooking.Status.BOOKED, chosen)
        )

    def test_06_cancel_a_class(self):
        member = self.no_classes_yet()
        later = timezone.now() + timedelta(days=2)
        session = next(
            session
            for session in ClassSession.objects.filter(
                starts_at__gt=later, is_cancelled=False
            ).order_by("starts_at")
            if not session.is_full()
        )
        booking = book_class(session, member)
        self.log_in()
        self.open("/classes/bookings/")
        expect(self.main.get_by_text(session.class_type.name).first).to_be_visible()
        self.press(re.compile("^Cancel"))
        expect(self.main.get_by_text("No classes booked.")).to_be_visible()
        booking.refresh_from_db()
        self.assertEqual(booking.status, ClassBooking.Status.CANCELLED)

    def test_07_log_a_set(self):
        self.log_in()
        self.press("Start this workout")
        plan = self.main.get_by_role("list").filter(has_text="sets")
        self.press(re.compile("."), within=plan.last)
        self.fill(**{"Weight (kg)": "22.5", "Reps": "9", "RIR": "2"})
        self.press("Save set")
        sets = self.main.get_by_role("region", name="Your sets")
        expect(sets).to_contain_text("22.5")
        saved = SetLog.objects.filter(session__member=self.member()).latest("pk")
        self.assertEqual((float(saved.weight_kg), saved.reps), (22.5, 9))

    def test_08_add_food(self):
        self.log_in()
        self.open("/nutrition/foods/")
        self.main.get_by_role("searchbox").fill("dal")
        self.press("Search")
        self.press("Add Dal tadka")
        eaten = FoodLog.objects.filter(member=self.member(), food__name="Dal tadka")
        expect(
            self.page.get_by_text(
                re.compile("Dal tadka.*(added|Added)|Added.*Dal tadka")
            ).first
        ).to_be_visible()
        self.open("/nutrition/")
        expect(
            self.main.get_by_role("button", name="Remove Dal tadka").first
        ).to_be_visible()
        self.assertTrue(eaten.filter(date=timezone.localdate()).exists())

    def test_09_report_an_injury_on_the_body_map(self):
        self.log_in()
        self.open("/assessments/injuries/new/")
        muscle = self.main.get_by_role("button", name="Calves, back view")
        expect(muscle).to_be_visible()
        muscle.click(position=muscle.evaluate(SPOT_ON_SHAPE))
        expect(self.main.get_by_label("Where does it hurt")).to_have_value(
            re.compile(".")
        )
        self.main.get_by_label("Pain now, from 0 to 10").fill("4")
        self.press("Save injury")
        expect(self.main.get_by_text("Calves").first).to_be_visible()
        injury = InjuryRecord.objects.filter(member=self.member()).latest("pk")
        self.assertEqual((injury.muscle_group.name, injury.pain_level), ("Calves", 4))

    def test_10_write_to_the_trainer(self):
        self.log_in()
        self.open("/training/messages/")
        self.press("Arjun Mehta", role="link")
        self.sees_title("Arjun Mehta")
        words = f"Can we start at 6:30 on Friday? ({self.screen['width']})"
        self.main.get_by_label("Message").fill(words)
        self.press("Send message")
        expect(self.main.get_by_text(words)).to_be_visible()
        self.assertTrue(Message.objects.filter(text=words).exists())


@tag("browser")
class PhoneTests(TenTasks, StaticLiveServerTestCase):
    screen = {"width": 390, "height": 844}


@tag("browser")
class DesktopTests(TenTasks, StaticLiveServerTestCase):
    screen = {"width": 1440, "height": 900}
