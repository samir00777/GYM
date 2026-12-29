"""The dummy Razorpay window in a real browser, on a phone and on a desktop."""

import re

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings, tag

from apps.billing.models import Payment
from apps.razorpay_demo.models import DemoPayment

from .test_ten_tasks import TenTasks, expect

PAY = re.compile("^Pay ₹")  # and not "Pay Later"


class DemoWindow(TenTasks):
    """Uses the demo gym and the helpers of the ten tasks, not the tasks themselves."""

    def setUp(self):
        gateway = override_settings(PAYMENT_GATEWAY="razorpay_demo")
        gateway.enable()
        self.addCleanup(gateway.disable)
        super().setUp()
        self.log_in()

    @property
    def window(self):
        return self.page.get_by_role("dialog", name=re.compile("."))

    def open_window(self):
        self.open("/billing/")
        self.main.get_by_role("link", name=re.compile("Choose|Buy|Join")).first.click()
        self.press(re.compile("Pay|Continue"))
        self.press(re.compile("^Pay "))
        expect(self.window.get_by_role("button", name=re.compile("^UPI"))).to_be_visible()

    def way(self, name):
        self.window.get_by_role("button", name=re.compile(f"^{name}")).first.click()

    def tap(self, name):
        self.window.get_by_role("button", name=name, exact=True).click()

    def last(self):
        return Payment.objects.latest("pk")

    def sees_receipt(self, method):
        expect(self.window.get_by_text("Payment Successful")).to_be_visible()
        self.sees_title("Payment received")
        self.assertEqual((self.last().status, self.last().method), ("PAID", method))

    def test_card_that_fails_and_then_works(self):
        self.open_window()
        self.way("Cards")
        number = self.window.get_by_label("Card number")
        number.fill("4111111111111111")
        self.tap(PAY)
        expect(self.window.get_by_role("alert").filter(visible=True)).to_contain_text(
            "Only the test cards work here."
        )
        self.assertFalse(DemoPayment.objects.filter(detail__contains="1111").exists())
        self.tap("Visa")
        self.tap(PAY)
        self.window.get_by_label("OTP", exact=True).fill("12")
        self.tap("Submit")
        expect(self.window.get_by_role("heading", name="Payment failed").last).to_be_visible()
        self.tap("Try again")
        self.way("Cards")
        self.tap(PAY)
        self.window.get_by_label("OTP", exact=True).fill("123456")
        self.tap("Submit")
        self.sees_receipt("CARD")

    def test_upi_app_and_upi_id(self):
        self.open_window()
        self.way("UPI")
        self.tap("PhonePe")
        self.tap("Decline")
        self.tap("Try again")
        self.way("UPI")
        self.tap("success@razorpay")
        self.tap("Verify and Pay")
        self.sees_receipt("UPI")

    def test_bank(self):
        self.open_window()
        self.way("Netbanking")
        self.tap(PAY)
        expect(self.window.get_by_text("Choose a bank.")).to_be_visible()
        self.window.get_by_label("Other banks").select_option("Canara Bank")
        self.tap(PAY)
        self.tap("Success")
        self.sees_receipt("NET_BANKING")

    def test_monthly_payment(self):
        self.open_window()
        self.way("EMI")
        self.window.get_by_role("radio", name=re.compile("x 6 months")).check()
        self.tap("Continue to the card")
        expect(self.window.get_by_text("HDFC Bank, 6 months")).to_be_visible()
        self.tap("RuPay")
        self.tap(PAY)
        self.window.get_by_label("OTP", exact=True).fill("4321")
        self.tap("Submit")
        self.sees_receipt("EMI")

    def test_leave_without_paying(self):
        self.open_window()
        self.page.keyboard.press("Escape")
        self.tap("No, go on")
        self.way("Wallet")
        self.window.get_by_role("radio", name="Mobikwik").check()
        self.tap(PAY)
        expect(self.window.get_by_role("button", name="Success")).to_be_visible()
        self.window.get_by_role("button", name=re.compile("^Using as")).click()
        expect(self.window.get_by_role("button", name="Success")).to_be_visible()
        self.tap("Close the payment window")
        self.tap("Yes, cancel")
        expect(self.page.get_by_text("did not go through").first).to_be_visible()
        self.assertEqual(self.last().status, "FAILED")
        self.assertEqual(self.last().failure_reason, "The payment was cancelled.")


for _name in [name for name in vars(TenTasks) if name.startswith("test_")]:
    setattr(DemoWindow, _name, None)


@tag("browser")
class PhoneDemoTests(DemoWindow, StaticLiveServerTestCase):
    screen = {"width": 390, "height": 844}


@tag("browser")
class DesktopDemoTests(DemoWindow, StaticLiveServerTestCase):
    screen = {"width": 1440, "height": 900}
