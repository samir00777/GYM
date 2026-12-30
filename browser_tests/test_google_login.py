"""Login with Google in a real browser. Google itself is played by this test."""

import re
import time
from unittest import mock
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings, tag

from apps.google_login.tests.test_google_login import KEYS, token_answer

from .test_ten_tasks import TenTasks, expect


class GoogleLogin(TenTasks):
    """Uses the demo gym and the helpers of the ten tasks, not the tasks themselves."""

    def setUp(self):
        keys = override_settings(**KEYS)
        keys.enable()
        self.addCleanup(keys.disable)
        super().setUp()
        # The database stays between the tests, so each one has a person of its own.
        self.person = f"{self._testMethodName}.{self.screen['width']}"
        self.email = f"{self.person}@gmail.com"
        # The page of Google is left out: the browser comes back at once, with a code.
        page = mock.patch("apps.google_login.google.login_address", self.play_google)
        page.start()
        self.addCleanup(page.stop)
        talk = mock.patch(
            "apps.google_login.google.urllib.request.urlopen",
            side_effect=lambda *args, **kwargs: self.answer(),
        )
        talk.start()
        self.addCleanup(talk.stop)

    def play_google(self, redirect_uri, state, nonce, verifier):
        self.nonce = nonce
        return f"{redirect_uri}?{urlencode({'state': state, 'code': 'abc'})}"

    def answer(self):
        return token_answer(
            iss="https://accounts.google.com",
            aud=KEYS["GOOGLE_CLIENT_ID"],
            exp=time.time() + 3600,
            nonce=self.nonce,
            sub=self.person,
            email=self.email,
            email_verified=True,
            name="Meera Joshi",
        )

    def test_welcome_card(self):
        self.open("/")
        card = self.page.get_by_role("complementary", name="Welcome to GainzFit")
        expect(card).to_be_visible()
        card.get_by_role("button", name="Close").click()
        expect(card).to_be_hidden()
        self.open("/faq/")
        expect(card).to_be_hidden()
        self.page.evaluate("localStorage.removeItem('gf-welcome')")
        self.open("/faq/")
        card.get_by_role("button", name="Continue with Google").click()
        self.sees_title("Finish your account")

    def test_join_log_out_and_come_back(self):
        self.open("/accounts/login/")
        self.press("Continue with Google")
        self.sees_title("Finish your account")
        self.fill(Mobile_number="9811122233", Date_of_birth="1996-03-14")
        self.main.get_by_role("checkbox", name=re.compile("I have read")).check()
        self.press("Create account")
        expect(self.page).to_have_url(re.compile("/members/"))
        user = get_user_model().objects.get(email=self.email)
        self.assertEqual(user.get_full_name(), "Meera Joshi")

        self.page.context.clear_cookies()
        self.open("/accounts/login/")
        self.press("Continue with Google")
        expect(self.page).to_have_url(re.compile("/members/"))
        self.open("/accounts/profile/")
        expect(self.main.get_by_role("button", name="Disconnect")).to_be_visible()


for _name in [name for name in vars(TenTasks) if name.startswith("test_")]:
    setattr(GoogleLogin, _name, None)


@tag("browser")
class PhoneGoogleTests(GoogleLogin, StaticLiveServerTestCase):
    screen = {"width": 390, "height": 844}


@tag("browser")
class DesktopGoogleTests(GoogleLogin, StaticLiveServerTestCase):
    screen = {"width": 1440, "height": 900}
