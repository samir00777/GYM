"""B3: a payment made at the provider always arrives, exactly once, also without a browser."""

import hashlib
import hmac
import io
import json
import urllib.error
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.storage import InMemoryStorage
from django.core.management import call_command
from django.test import (
    Client,
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
)
from django.urls import reverse
from django.utils import timezone

from apps.administration.models import AuditLog
from apps.billing import services, webhooks
from apps.billing.gateways import DummyGateway, GatewayError, RazorpayGateway
from apps.billing.models import Invoice, Payment, WebhookEvent
from apps.core.testing import make_branch, make_member, make_plan, make_user
from apps.notifications.models import Delivery

KEYS = {
    "PAYMENT_GATEWAY": "razorpay",
    "RAZORPAY_KEY_ID": "key",
    "RAZORPAY_KEY_SECRET": "secret",
    "RAZORPAY_WEBHOOK_SECRET": "hook",
}
HOOK = "/billing/webhook/razorpay/"
ASK = "apps.billing.gateways.RazorpayGateway._ask"


def sign(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def entity(order="order_1", amount=118000, **fields):
    """A payment as Razorpay writes it."""
    return {
        "id": "pay_1",
        "order_id": order,
        "amount": amount,
        "currency": "INR",
        "status": "captured",
        "error_description": None,
        **fields,
    }


def message(name="payment.captured", payment=None, **parts):
    payload = {key: {"entity": value} for key, value in parts.items()}
    if payment is not None:
        payload["payment"] = {"entity": payment}
    return {"entity": "event", "event": name, "payload": payload}


@override_settings(**KEYS)
class WebhookTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member()
        self.plan = make_plan(price=1000, joining_fee=0)
        with mock.patch(ASK, return_value={"id": "order_1"}):
            self.payment = services.start_membership(
                self.member, self.plan, self.member.branch, timezone.localdate()
            )
        # The provider sends no cookie, and its messages need no CSRF token.
        self.provider = Client(enforce_csrf_checks=True)
        self.client.force_login(self.member.user)
        field = Invoice._meta.get_field("pdf")
        patcher = mock.patch.object(field, "storage", InMemoryStorage())
        patcher.start()
        self.addCleanup(patcher.stop)

    def hook(self, body, event_id="evt_1", secret="hook"):
        raw = json.dumps(body).encode()
        with self.captureOnCommitCallbacks(execute=True):
            answer = self.provider.post(
                HOOK,
                raw,
                "application/json",
                headers={
                    "X-Razorpay-Signature": sign(secret, raw),
                    "X-Razorpay-Event-Id": event_id,
                },
            )
        self.payment.refresh_from_db()
        return answer.status_code

    def callback(self, payment_id="pay_1", **proof):
        proof = {
            "order_id": "order_1",
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sign("secret", f"order_1|{payment_id}".encode()),
        } | proof
        answer = self.client.post(reverse("billing:callback"), proof)
        self.payment.refresh_from_db()
        return answer

    def delivered_once(self):
        self.assertEqual(self.payment.status, "PAID")
        self.assertEqual(self.payment.gateway_payment_id, "pay_1")
        self.assertIsNotNone(self.payment.fulfilled_at)
        self.assertFalse(self.payment.needs_check)
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertTrue(self.member.has_active_membership())
        received = self.member.user.notifications.filter(title="Payment received")
        self.assertEqual(received.count(), 1)

    # Who comes first wins

    def test_b3_browser_closed_after_the_payment(self):
        self.assertEqual(self.hook(message(payment=entity())), 200)
        self.delivered_once()

    def test_webhook_then_browser(self):
        self.hook(message(payment=entity()))
        self.assertRedirects(
            self.callback(), reverse("billing:success", args=[self.payment.pk])
        )
        self.delivered_once()

    def test_browser_then_webhook(self):
        self.callback()
        self.hook(message(payment=entity()))
        self.hook(message("order.paid", payment=entity()), "evt_2")
        self.delivered_once()

    def test_browser_and_webhook_at_the_same_moment(self):
        """The webhook comes in while the browser's answer is being worked on."""
        real = Payment.mark_paid

        def hook_in_between(payment, provider_id=""):
            with mock.patch.object(Payment, "mark_paid", real):
                self.hook(message(payment=entity()))
            return real(payment, provider_id)

        with mock.patch.object(Payment, "mark_paid", hook_in_between):
            self.callback()
        self.delivered_once()

    def test_same_event_twice(self):
        for _ in range(2):
            self.assertEqual(self.hook(message(payment=entity())), 200)
        self.delivered_once()
        self.assertEqual(WebhookEvent.objects.get().attempts, 1)

    def test_a_message_that_was_left_behind_is_finished_later(self):
        self.hook(message(payment=entity()))
        WebhookEvent.objects.update(processed_at=None)
        self.assertEqual(webhooks.reconcile_open_payments()["events"], 1)
        self.assertIsNotNone(WebhookEvent.objects.get().processed_at)
        self.delivered_once()

    def test_the_provider_is_asked_only_about_its_own_open_payments(self):
        with mock.patch(ASK) as line:
            Payment.objects.update(gateway="cash")
            self.assertEqual(services.check_payment(self.payment), "open")
            Payment.objects.update(status=Payment.Status.PAID)
            self.assertEqual(services.check_payment(self.payment), "paid")
        line.assert_not_called()

    def test_ten_wrong_coupon_codes_are_enough(self):
        user = self.member.user
        for text in [*["do not know"] * 10, "Too many wrong codes"]:
            with self.assertRaisesMessage(ValidationError, text):
                services.try_coupon("NOPE", None, user)
        self.assertIsNone(services.try_coupon("", None, user))

    def test_paid_after_a_failed_try(self):
        failed = entity(status="failed", id="pay_0", error_description="No balance")
        self.hook(message("payment.failed", failed))
        self.assertEqual(self.payment.status, "FAILED")
        self.assertEqual(self.payment.failure_reason, "No balance")
        self.hook(message(payment=entity()), "evt_2")
        self.delivered_once()
        self.assertEqual(self.payment.failure_reason, "")
        # Messages can come in the wrong order.
        self.hook(message("payment.failed", failed), "evt_3")
        self.delivered_once()

    def test_payment_after_the_order_was_closed(self):
        membership = self.payment.subscriptions.get()
        membership.cancel("Not paid")
        self.hook(message(payment=entity()))
        self.delivered_once()

    # What must not happen

    def test_wrong_signature_changes_nothing(self):
        for secret in ("other", ""):
            with self.assertLogs("apps.billing.views", "WARNING") as log:
                status = self.hook(message(payment=entity()), secret=secret)
            self.assertEqual(status, 400)
            self.assertNotIn("order_1", str(log.output))
        self.assertEqual(self.payment.status, "CREATED")
        self.assertFalse(WebhookEvent.objects.exists())
        with override_settings(RAZORPAY_WEBHOOK_SECRET=""):
            with self.assertLogs("apps.billing.views", "WARNING"):
                self.assertEqual(self.hook(message(), secret=""), 400)

    def test_only_the_provider_in_use_may_report(self):
        for path in ("dummy", "other"):
            answer = self.provider.post(
                f"/billing/webhook/{path}/", b"{}", "text/plain"
            )
            self.assertEqual(answer.status_code, 404)
        self.assertEqual(self.provider.get(HOOK).status_code, 405)

    def test_one_paisa_too_little_is_a_task_for_the_staff(self):
        manager = make_user("BRANCH_MANAGER", home_branch=self.member.branch)
        for changes in ({"amount": 117999}, {"currency": "USD"}):
            with self.assertLogs("apps.billing.services", "ERROR"):
                self.hook(message(payment=entity(**changes)), str(changes))
            self.assertEqual(self.payment.status, "CREATED")
            self.assertTrue(self.payment.needs_check)
        self.assertFalse(self.member.has_active_membership())
        self.assertEqual(list(services.payments_to_check(manager)), [self.payment])
        self.assertEqual(manager.notifications.count(), 2)

    def test_unknown_orders_and_events_are_answered(self):
        for number, body in enumerate(
            (
                message(payment=entity(order="order_9")),
                message(payment=entity(order=None)),
                message("invoice.paid", payment=entity()),
                message("payment.dispute.created", entity(id="pay_9")),
                {"event": "something.new"},
            )
        ):
            self.assertEqual(self.hook(body, f"evt_{number}"), 200)
        self.assertEqual(self.payment.status, "CREATED")
        self.assertEqual(WebhookEvent.objects.exclude(processed_at=None).count(), 5)

    def test_second_payment_for_the_same_order(self):
        self.callback()
        with self.assertLogs("apps.billing.services", "ERROR"):
            self.hook(message(payment=entity(id="pay_2")))
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertIn("second time with pay_2", self.payment.failure_reason)

    def test_event_that_breaks_is_sent_again(self):
        with (
            mock.patch("apps.billing.webhooks.confirm_payment", side_effect=OSError),
            self.assertLogs("apps.billing.webhooks", "ERROR"),
        ):
            self.assertEqual(self.hook(message(payment=entity())), 500)
        self.assertEqual(WebhookEvent.objects.get().error, "OSError: ")
        self.assertEqual(self.hook(message(payment=entity())), 200)
        self.delivered_once()

    def test_paid_but_not_delivered_is_tried_again(self):
        broken = {"MEMBERSHIP": mock.Mock(side_effect=ValueError("no plan"))}
        with (
            mock.patch.dict(services._FULFIL, broken),
            self.assertLogs("apps.billing.services", "ERROR"),
        ):
            self.callback()
        self.assertEqual(self.payment.status, "PAID")
        self.assertIsNone(self.payment.fulfilled_at)
        self.assertIn("not delivered yet: no plan", self.payment.failure_reason)
        self.assertEqual(webhooks.reconcile_open_payments()["delivered"], 1)
        self.payment.refresh_from_db()
        self.delivered_once()

    # Disputes

    def test_dispute(self):
        self.callback()
        with self.assertLogs("apps.billing.services", "ERROR"):
            self.hook(message("payment.dispute.created", entity()))
        self.assertEqual(self.payment.status, "DISPUTED")
        self.assertTrue(self.payment.needs_check)
        self.assertTrue(self.member.has_active_membership())
        self.hook(message("payment.dispute.won", entity()), "evt_2")
        self.assertEqual(
            (self.payment.status, self.payment.needs_check), ("PAID", False)
        )

    def test_lost_dispute_is_a_refund(self):
        self.callback()
        with self.assertLogs("apps.billing.services", "ERROR"):
            self.hook(message("payment.dispute.created", entity()))
            self.hook(message("payment.dispute.lost", entity()), "evt_2")
        self.hook(message("payment.dispute.closed", entity()), "evt_3")
        self.assertEqual(
            (self.payment.status, self.payment.refunded_amount), ("REFUNDED", 1180)
        )
        self.assertIn("lost", self.payment.failure_reason)
        self.assertTrue(self.payment.needs_check)
        self.assertEqual(self.payment.refunds.get().credit_note.gst_amount, 180)

    # Reconciliation

    def reconcile(self, tries, age=timedelta(minutes=11)):
        Payment.objects.filter(pk=self.payment.pk).update(
            created_at=timezone.now() - age
        )
        answer = tries if isinstance(tries, Exception) else [{"items": tries}]
        with mock.patch(ASK, side_effect=answer) as ask:
            count = webhooks.reconcile_open_payments()
        self.payment.refresh_from_db()
        return count, ask

    def test_reconciliation_finds_a_lost_payment(self):
        count, ask = self.reconcile([entity(id="pay_0", status="failed"), entity()])
        ask.assert_called_once_with(
            "https://api.razorpay.com/v1/orders/order_1/payments"
        )
        self.assertEqual((count["asked"], count["paid"]), (1, 1))
        self.delivered_once()

    def test_reconciliation_asks_only_about_open_payments(self):
        for age in (timedelta(minutes=9), timedelta(days=3, minutes=1)):
            self.assertEqual(self.reconcile([entity()], age)[0]["asked"], 0)
        self.assertEqual(self.reconcile([])[0]["open"], 1)
        self.assertEqual(self.payment.status, "CREATED")
        self.assertEqual(self.reconcile([entity(status="created")])[0]["pending"], 1)
        self.assertEqual(self.payment.status, "CREATED")
        self.reconcile([], timedelta(hours=25))
        self.assertEqual(self.payment.status, "FAILED")
        self.assertEqual(self.reconcile([], timedelta(hours=25))[0]["asked"], 0)

    def test_reconciliation_tells_the_member_about_a_failure_once(self):
        refused = [entity(status="failed", error_description="Limit reached")]
        for _ in range(2):
            self.assertEqual(self.reconcile(refused)[0]["failed"], 1)
        told = self.member.user.notifications.filter(
            title="Your payment did not go through"
        )
        self.assertEqual(told.count(), 1)
        self.assertEqual(self.payment.failure_reason, "Limit reached")

    def test_reconciliation_stops_when_the_provider_is_down(self):
        for number in range(5):
            self.payment.pk = None
            self.payment.gateway_order_id = f"order_x{number}"
            self.payment.save()
        Payment.objects.update(created_at=timezone.now() - timedelta(hours=1))
        with (
            mock.patch(ASK, side_effect=GatewayError("down")),
            self.assertLogs("apps.billing.services", "ERROR"),
        ):
            count = webhooks.reconcile_open_payments()
        self.assertEqual((count["asked"], count["unknown"]), (3, 3))

    def test_command_writes_one_summary_a_day(self):
        self.callback()
        Payment.objects.update(paid_at=timezone.now() - timedelta(days=1))
        output = StringIO()
        for _ in range(2):
            call_command("reconcile_payments", stdout=output)
        self.assertIn("Asked about 0 open payments", output.getvalue())
        entry = AuditLog.objects.get(model_name="Payments of the day")
        self.assertEqual(
            (entry.changes["paid"], entry.changes["amount"]), (1, "1180.00")
        )

    def test_old_events_are_forgotten(self):
        self.hook(message(payment=entity()))
        WebhookEvent.objects.update(received_at=timezone.now() - timedelta(days=91))
        webhooks.reconcile_open_payments()
        self.assertFalse(WebhookEvent.objects.exists())

    # What the member sees

    def test_page_waits_while_the_bank_works(self):
        status = reverse("billing:payment_status", args=[self.payment.pk])
        receipt = reverse("billing:success", args=[self.payment.pk])
        waiting = {"items": [entity(status="created")]}
        with mock.patch(ASK, return_value=waiting) as ask:
            answer = self.callback(razorpay_signature="", razorpay_payment_id="")
            self.assertRedirects(answer, status)
            self.assertContains(self.client.get(status), "We are checking your payment")
            asked = ask.call_count
            part = self.client.get(f"{status}?try=1", headers={"HX-Request": "true"})
            self.assertEqual(ask.call_count, asked)  # Not again within 8 seconds.
            self.assertContains(part, f"{status}?try=2")
            self.assertNotContains(part, "<html")
            last = self.client.get(f"{status}?try=20", headers={"HX-Request": "true"})
            self.assertContains(last, "Your money is safe")
            self.assertContains(last, str(self.payment.pk))
            self.assertNotContains(last, "hx-get")
            self.assertNotContains(last, "fail")
        self.hook(message(payment=entity()))
        answer = self.client.get(status, headers={"HX-Request": "true"})
        self.assertEqual(answer["HX-Redirect"], receipt)
        self.assertRedirects(self.client.get(status), receipt)

    def test_page_when_the_provider_does_not_answer(self):
        status = reverse("billing:payment_status", args=[self.payment.pk])
        with (
            mock.patch(ASK, side_effect=GatewayError("down")),
            self.assertLogs("apps.billing.services", "ERROR"),
        ):
            answer = self.callback(razorpay_signature="wrong")
            self.assertRedirects(answer, status)

    def test_refused_payment_can_be_tried_again(self):
        refused = {"items": [entity(status="failed", error_description="No balance")]}
        with mock.patch(ASK, return_value=refused):
            answer = self.client.post(
                reverse("billing:callback"), {"order_id": "order_1"}, follow=True
            )
        self.assertContains(answer, "did not go through")
        self.assertContains(answer, "razorpay-data")
        self.callback()
        self.delivered_once()

    def test_coming_back_to_the_pay_page_never_pays_twice(self):
        Payment.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        receipt = reverse("billing:success", args=[self.payment.pk])
        with mock.patch(ASK, return_value={"items": [entity(status="authorized")]}):
            answer = self.client.get(receipt)
        self.assertRedirects(
            answer,
            reverse("billing:payment_status", args=[self.payment.pk]),
            fetch_redirect_response=False,
        )
        with mock.patch(ASK, return_value={"items": [entity()]}):
            self.assertContains(
                self.client.get(receipt, follow=True), "Payment received"
            )

    def test_status_page_is_private(self):
        self.client.force_login(make_member(self.member.branch).user)
        status = reverse("billing:payment_status", args=[self.payment.pk])
        self.assertEqual(self.client.get(status).status_code, 404)

    # The list for the staff

    def test_staff_check_a_payment(self):
        page = "/billing/payments/check/"
        with self.assertLogs("apps.billing.services", "ERROR"):
            services.flag_payment(self.payment, "Something is odd")
        with self.assertNoLogs("apps.billing.services", "ERROR"):
            services.flag_payment(self.payment, "Something  is odd")
        self.assertEqual(self.client.get(page).status_code, 403)
        self.client.force_login(make_user("BRANCH_MANAGER", home_branch=make_branch()))
        self.assertNotContains(self.client.get(page), "Something is odd")
        post = {"pk": self.payment.pk, "action": "done"}
        self.assertEqual(self.client.post(page, post).status_code, 404)
        self.client.force_login(
            make_user("BRANCH_MANAGER", home_branch=self.member.branch)
        )
        self.assertContains(self.client.get(page), "Something is odd")
        dashboard = self.client.get(reverse("administration:dashboard"))
        self.assertContains(dashboard, "1 payment needs a check")
        with mock.patch(ASK, return_value={"items": []}):
            answer = self.client.post(page, {**post, "action": "ask"}, follow=True)
        self.assertContains(answer, "nobody has tried to pay it")
        self.assertContains(self.client.post(page, post, follow=True), "Nothing to do")
        entry = AuditLog.objects.filter(model_name="Payment").latest("pk")
        self.assertEqual(entry.changes, {"checked": "Something is odd"})


@override_settings(**KEYS)
class WebhookSpeedTests(TransactionTestCase):
    def test_provider_does_not_wait_for_the_mail_server(self):
        """Razorpay waits 5 seconds. The emails leave with the next send_due_reminders."""
        member = make_member()
        with mock.patch(ASK, return_value={"id": "order_1"}):
            services.start_membership(
                member, make_plan(price=1000), member.branch, timezone.localdate()
            )
        due = int(Payment.objects.get().amount * 100)
        raw = json.dumps(message(payment=entity(amount=due))).encode()
        field = Invoice._meta.get_field("pdf")
        with mock.patch.object(field, "storage", InMemoryStorage()):
            answer = self.client.post(
                HOOK,
                raw,
                "application/json",
                headers={"X-Razorpay-Signature": sign("hook", raw)},
            )
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(mail.outbox, [])
        waiting = Delivery.objects.filter(status="WAITING", user=member.user)
        self.assertTrue(waiting.filter(template_key="invoice").exists())
        # One email for one payment: the notice comes only inside the site.
        self.assertEqual(waiting.filter(channel="email").count(), 1)
        self.assertTrue(member.user.notifications.exists())


@override_settings(**KEYS)
class RazorpayCallTests(SimpleTestCase):
    """What goes over the line, without a line."""

    payment = Payment(pk=7, amount=1180, gateway_payment_id="pay_1")

    def call(self, answer):
        if not isinstance(answer, Exception):
            answer = [io.BytesIO(json.dumps(answer).encode())]
        return mock.patch(
            "apps.billing.gateways.urllib.request.urlopen", side_effect=answer
        )

    def test_refund(self):
        answer = {
            "id": "rfnd_1",
            "payment_id": "pay_1",
            "amount": 50050,
            "status": "pending",
            "receipt": "gainzfit-refund-3",
        }
        with self.call(answer) as line:
            refund = RazorpayGateway().refund(self.payment, 500.5, "gainzfit-refund-3")
        request = line.call_args.args[0]
        self.assertEqual(
            request.full_url, "https://api.razorpay.com/v1/payments/pay_1/refund"
        )
        self.assertEqual(json.loads(request.data)["amount"], 50050)
        self.assertEqual(
            request.get_header("X-refund-idempotency"), "gainzfit-refund-3"
        )
        self.assertEqual((refund.status, str(refund.amount)), ("pending", "500.5"))

    def test_problems_have_one_kind_of_error(self):
        refused = urllib.error.HTTPError(
            "", 400, "", {}, io.BytesIO(b'{"error": {"description": "Too old"}}')
        )
        with self.call(refused), self.assertRaisesMessage(GatewayError, "Too old"):
            RazorpayGateway().refund(self.payment, 1, "x")
        broken = urllib.error.HTTPError("", 502, "", {}, io.BytesIO(b"<html>"))
        with self.call(broken), self.assertRaisesMessage(GatewayError, "status 502"):
            RazorpayGateway().fetch_order_payments("order_1")
        for answer in (TimeoutError(), {"items": [{}]}, {}, [], {"items": None}):
            with self.call(answer), self.assertRaises(GatewayError):
                RazorpayGateway().fetch_order_payments("order_1")
        with self.call({"id": ""}), self.assertRaises(GatewayError):
            RazorpayGateway().create_order(self.payment)
        with self.call({}), self.assertRaises(GatewayError):
            RazorpayGateway().refund(self.payment, 1, "x")


class DummyWebhookTests(TestCase):
    def test_test_gateway_understands_a_signed_message(self):
        member = make_member()
        payment = services.start_membership(
            member,
            make_plan(price=1000, joining_fee=0),
            member.branch,
            timezone.localdate(),
        )
        body = {
            "event": "paid",
            "id": "x",
            "order_id": payment.gateway_order_id,
            "amount": "1180",
        }
        raw = json.dumps(body).encode()
        from django.conf import settings

        answer = self.client.post(
            "/billing/webhook/dummy/",
            raw,
            "application/json",
            headers={"X-Signature": sign(settings.SECRET_KEY, raw)},
        )
        self.assertEqual(answer.status_code, 200)
        self.assertTrue(member.has_active_membership())
        self.assertEqual(DummyGateway().fetch_order_payments("x"), [])
