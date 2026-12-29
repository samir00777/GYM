"""The dummy provider, and a purchase in the site that is paid with it."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import InMemoryStorage
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.administration.services import without_samples
from apps.billing import services as billing
from apps.billing.forms import CheckoutForm
from apps.billing.gateways import GatewayError
from apps.billing.models import Invoice, Payment
from apps.core.testing import make_member, make_plan, make_user
from apps.razorpay_demo import catalog, services
from apps.razorpay_demo.gateway import RazorpayDemoGateway
from apps.razorpay_demo.models import DemoOrder, DemoPayment, DemoRefund

VISA = next(iter(catalog.TEST_CARDS))
WAYS = (
    ("upi", {"vpa": "success@razorpay"}, "collect", "success@razorpay"),
    ("upi", {"app": "PhonePe"}, "approve", "PhonePe"),
    ("card", {"number": VISA}, "otp", "Visa card ending 1007"),
    ("netbanking", {"bank": "Canara Bank"}, "bank", "Canara Bank"),
    ("wallet", {"wallet": "Mobikwik"}, "bank", "Mobikwik"),
    ("paylater", {"provider": "Simpl"}, "otp", "Simpl"),
    (
        "emi",
        {"bank": "HDFC Bank", "months": "6", "number": VISA},
        "otp",
        "HDFC Bank, 6 months, Visa card ending 1007",
    ),
)


class CatalogTests(SimpleTestCase):
    def test_monthly_plans(self):
        plans = catalog.emi_plans(Decimal(12000))
        self.assertEqual([plan["months"] for plan in plans], [3, 6, 9, 12])
        self.assertEqual(plans[3]["monthly"], Decimal("1083.10"))
        for plan in plans:
            self.assertGreater(plan["total"], 12000)


class ProviderTests(TestCase):
    def setUp(self):
        self.order_id = services.create_order(118000, receipt="payment-1")["id"]

    def start(self, method="card", **data):
        return services.start_payment(self.order_id, method, data or {"number": VISA})

    def test_ids_look_like_those_of_razorpay(self):
        self.assertRegex(self.order_id, r"^order_\w{14}$")
        self.assertRegex(self.start().payment_id, r"^pay_\w{14}$")

    def test_every_way_to_pay(self):
        for method, data, step, detail in WAYS:
            payment = services.start_payment(self.order_id, method, data)
            self.assertEqual(services.next_step(payment), step)
            self.assertEqual(payment.detail, detail)

    def test_wrong_choices_name_the_field(self):
        for method, data, field in (
            ("upi", {"vpa": "somebody@okbank"}, "vpa"),
            ("upi", {"app": "Other"}, "app"),
            ("card", {"number": "4111111111111111"}, "number"),
            ("card", {}, "number"),
            ("emi", {"bank": "Other"}, "bank"),
            ("emi", {"bank": "HDFC Bank", "months": "5"}, "months"),
            ("netbanking", {}, "bank"),
            ("wallet", {}, "wallet"),
            ("paylater", {}, "provider"),
            ("gold", {}, ""),
        ):
            with self.assertRaises(services.DemoError) as caught:
                services.start_payment(self.order_id, method, data)
            self.assertEqual(caught.exception.field, field, method)
        self.assertFalse(DemoPayment.objects.exists())

    def test_a_card_number_is_never_stored(self):
        payment = self.start()
        stored = DemoPayment.objects.filter(pk=payment.pk).values().get()
        self.assertNotIn(VISA, str(stored))

    def test_otp_rules(self):
        for otp, status in (
            ("123", "failed"),
            ("", "failed"),
            ("12345678901", "failed"),
            ("abcd", "failed"),
            ("1234", "captured"),
        ):
            payment = services.finish_payment(self.start(), otp)
            self.assertEqual(payment.status, status, otp)

    def test_bank_and_upi_answers(self):
        for method, data, answer, status in (
            ("netbanking", {"bank": "Yes Bank"}, "failure", "failed"),
            ("upi", {"app": "BHIM"}, "cancel", "failed"),
            ("upi", {"vpa": "FAILURE@razorpay "}, "success", "failed"),
            ("upi", {"vpa": "success@razorpay"}, "", "captured"),
        ):
            payment = services.start_payment(self.order_id, method, data)
            self.assertEqual(services.finish_payment(payment, answer).status, status)
        self.assertEqual(DemoOrder.objects.get().status, "paid")

    def test_the_first_answer_counts(self):
        payment = services.finish_payment(self.start(), "cancel")
        self.assertEqual(payment.error, services.CANCELLED)
        self.assertEqual(services.finish_payment(payment, "1234").status, "failed")

    def test_a_paid_order_cannot_be_paid_again(self):
        services.finish_payment(self.start(), "1234")
        with self.assertRaises(services.DemoError) as caught:
            self.start()
        self.assertTrue(caught.exception.is_paid)
        with self.assertRaises(services.DemoError):
            services.start_payment("order_unknown", "card", {"number": VISA})

    def test_a_new_try_ends_the_old_one(self):
        first, second = self.start(), self.start()
        first.refresh_from_db()
        self.assertEqual((first.status, second.status), ("failed", "created"))

    def test_a_forgotten_try_ends_by_itself(self):
        payment = self.start()
        (item,) = services.order_payments(self.order_id)["items"]
        self.assertEqual((item["status"], item["amount"]), ("created", 118000))
        old = timezone.now() - timedelta(minutes=16)
        DemoPayment.objects.update(created_at=old)
        self.assertEqual(services._why_refused(payment, "1234"), "")
        late = services.finish_payment(payment, "1234")
        self.assertEqual((late.status, late.error), ("failed", services.TIMED_OUT))
        DemoPayment.objects.update(status="created", error="")
        (item,) = services.order_payments(self.order_id)["items"]
        self.assertEqual(item["error_description"], services.TIMED_OUT)

    def test_refunds(self):
        payment = services.finish_payment(self.start(), "1234")
        first = services.create_refund(payment.payment_id, 18000, "refund-1")
        again = services.create_refund(payment.payment_id, 18000, "refund-1")
        self.assertEqual(first["id"], again["id"])
        with self.assertRaises(services.DemoError):
            services.create_refund(payment.payment_id, 100001, "refund-2")
        services.create_refund(payment.payment_id, 100000, "refund-3")
        payment.refresh_from_db()
        self.assertEqual(payment.status, "refunded")
        with self.assertRaises(services.DemoError):
            services.create_refund("pay_unknown", 100, "refund-4")
        for record in (payment, payment.order, DemoRefund.objects.first()):
            self.assertIn("_", str(record))


@override_settings(PAYMENT_GATEWAY="razorpay_demo")
class PurchaseTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.plan = make_plan(price=1000, joining_fee=0)
        self.client.force_login(self.member.user)
        field = Invoice._meta.get_field("pdf")
        patcher = mock.patch.object(field, "storage", InMemoryStorage())
        patcher.start()
        self.addCleanup(patcher.stop)

    def checkout(self):
        page = self.client.post(
            reverse("billing:checkout"),
            {
                "plan": self.plan.pk,
                "branch": self.member.branch_id,
                "start_date": timezone.localdate().isoformat(),
                "coupon_code": "",
                "method": "UPI",
            },
        )
        return page, Payment.objects.latest("pk")

    def start(self, payment, method="card", client=None, **data):
        return (client or self.client).post(
            reverse("razorpay_demo:start"),
            {
                "order_id": payment.gateway_order_id,
                "method": method,
                **(data or {"number": VISA}),
            },
        )

    def finish(self, payment_id, answer, client=None):
        return (client or self.client).post(
            reverse("razorpay_demo:finish", args=[payment_id]), {"answer": answer}
        )

    def callback(self, payment, answer=None):
        return self.client.post(
            reverse("billing:callback"),
            {"order_id": payment.gateway_order_id, **(answer or {})},
            follow=True,
        )

    def pay(self, payment, method="card", **data):
        started = self.start(payment, method, **data).json()
        return self.finish(started["payment_id"], "1234").json()["answer"]

    def test_the_page_holds_the_window(self):
        page, payment = self.checkout()
        self.assertContains(page, "Dummy checkout, no real money")
        self.assertContains(page, "razorpay_demo/checkout.js")
        self.assertContains(page, "No money is taken".lower())
        self.assertNotContains(page, "checkout.razorpay.com")
        self.assertEqual(payment.gateway, "razorpay_demo")
        self.assertTrue(payment.is_test)

    def test_buy_a_membership(self):
        _, payment = self.checkout()
        page = self.callback(payment, self.pay(payment))
        self.assertContains(page, "Payment received")
        self.assertContains(page, "This was a test payment, no money was taken.")
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.method), ("PAID", "CARD"))
        self.assertEqual(self.member.subscriptions.get().status, "ACTIVE")
        self.assertTrue(Invoice.objects.filter(payment=payment).exists())

    def test_the_receipt_names_the_way_that_was_used(self):
        for method, data, name in (
            ("paylater", {"provider": "Simpl"}, "PAY_LATER"),
            ("emi", {"bank": "Axis Bank", "months": "3", "number": VISA}, "EMI"),
        ):
            _, payment = self.checkout()
            self.pay(payment, method, **data)
            payment.refresh_from_db()
            self.assertEqual(payment.method, name)

    def test_a_made_up_signature_pays_nothing(self):
        _, payment = self.checkout()
        fake = {"razorpay_payment_id": "pay_1", "razorpay_signature": "0" * 64}
        self.callback(payment, fake)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "CREATED")
        # The signature of another order does not help either.
        _, other = self.checkout()
        self.callback(payment, self.pay(other))
        payment.refresh_from_db()
        self.assertEqual(payment.status, "CREATED")

    def test_a_refused_payment_can_be_tried_again(self):
        _, payment = self.checkout()
        started = self.start(payment).json()
        answer = self.finish(started["payment_id"], "12").json()
        self.assertEqual(answer["error"]["reason"], "payment_failed")
        self.assertNotIn("answer", answer)
        page = self.callback(payment)
        self.assertContains(page, "did not go through")
        payment.refresh_from_db()
        self.assertEqual(payment.failure_reason, services.WRONG_OTP)
        self.assertContains(
            self.callback(payment, self.pay(payment)), "Payment received"
        )

    def test_the_way_back_got_lost(self):
        """Paid, but the browser was closed before the site heard of it."""
        _, payment = self.checkout()
        self.pay(payment)
        again = self.start(payment)
        self.assertEqual((again.status_code, again.json()["is_paid"]), (400, True))
        self.assertContains(self.callback(payment), "Payment received")

    def test_wrong_card_gets_a_readable_answer(self):
        _, payment = self.checkout()
        answer = self.start(payment, number="4111111111111111")
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(answer.json()["error"]["field"], "number")

    def test_nobody_reaches_the_payment_of_somebody_else(self):
        _, payment = self.checkout()
        started = self.start(payment).json()
        stranger = self.client_class()
        stranger.force_login(make_member(email="other@example.com").user)
        self.assertEqual(self.start(payment, client=stranger).status_code, 404)
        answer = self.finish(started["payment_id"], "1234", client=stranger)
        self.assertEqual(answer.status_code, 404)
        self.assertEqual(self.start(payment, client=self.client_class()).status_code, 302)
        trainer = self.client_class()
        trainer.force_login(make_user("TRAINER"))
        self.assertEqual(self.start(payment, client=trainer).status_code, 403)
        self.assertEqual(self.client.get(reverse("razorpay_demo:start")).status_code, 405)

    def test_closed_while_another_service_is_in_use(self):
        _, payment = self.checkout()
        for name in ("dummy", "razorpay"):
            with override_settings(PAYMENT_GATEWAY=name):
                self.assertEqual(self.start(payment).status_code, 404)

    def test_refund_goes_through_the_code_of_the_real_gateway(self):
        _, payment = self.checkout()
        self.callback(payment, self.pay(payment))
        payment.refresh_from_db()
        gateway = billing.get_gateway()
        refund = gateway.refund(payment, Decimal(180), "refund-9")
        self.assertEqual((refund.status, refund.amount), ("processed", 180))
        with self.assertRaisesMessage(GatewayError, "more than what is left"):
            gateway.refund(payment, Decimal(5000), "refund-10")

    def test_gateway_refuses_what_it_does_not_know(self):
        gateway = RazorpayDemoGateway()
        with self.assertRaises(GatewayError):
            gateway._ask("https://api.razorpay.com/v1/other")
        answer = self.client.post(
            reverse("billing:webhook", args=["razorpay_demo"]),
            b"{}",
            content_type="application/json",
        )
        self.assertEqual(answer.status_code, 400)

    def test_test_money_is_not_counted_as_sales(self):
        from apps.administration.services import _within

        _, payment = self.checkout()
        with without_samples():
            self.assertFalse(_within(Payment.objects.all(), None).exists())
        self.assertIn(payment.gateway, settings.TEST_GATEWAYS)

    def test_the_checkout_does_not_ask_for_ways_of_the_window(self):
        form = CheckoutForm(member=self.member)
        names = [value for value, _ in form.fields["method"].choices]
        self.assertEqual(names, ["UPI", "CARD", "NET_BANKING", "EMI"])


class AdminTests(TestCase):
    def test_lists_are_read_only(self):
        order = DemoOrder.objects.create(amount=118000)
        payment = order.payments.create(method="upi", detail="BHIM", status="captured")
        services.create_refund(payment.payment_id, 5000, "refund-1")
        boss = get_user_model().objects.create_superuser(
            email="boss@example.com", password="Strong#Pass123"
        )
        self.client.force_login(boss)
        for table, text in (
            ("demoorder", "₹1,180.00"),
            ("demopayment", "BHIM"),
            ("demorefund", "₹50.00"),
        ):
            url = reverse(f"admin:razorpay_demo_{table}_changelist")
            self.assertContains(self.client.get(url), text)
            add = reverse(f"admin:razorpay_demo_{table}_add")
            self.assertEqual(self.client.get(add).status_code, 403)
