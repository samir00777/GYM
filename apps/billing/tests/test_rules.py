"""Money rules for unusual moments: gateway down, late payment, frozen, shared plans."""

import urllib.error
from datetime import timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.storage import InMemoryStorage
from django.db import IntegrityError
from django.http import Http404
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from reportlab.platypus import Paragraph

from apps.billing import services
from apps.billing.forms import CheckoutForm, FreezeForm
from apps.billing.gateways import GatewayError, PaymentGateway, RazorpayGateway
from apps.billing.models import CreditWallet, Invoice, Payment, Subscription
from apps.classes.services import book_class
from apps.classes.tests.test_models import make_session
from apps.core.models import SiteSetting
from apps.core.testing import (
    form_error,
    give_membership,
    make_member,
    make_plan,
    make_user,
)

from .test_models import make_coupon, pay

KEYS = {"RAZORPAY_KEY_ID": "key", "RAZORPAY_KEY_SECRET": "secret"}


class GatewayTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.payment = Payment.objects.create(
            member=self.member, amount=1180, method="UPI", gateway_order_id="order_1"
        )

    def test_base_class_only_describes_a_gateway(self):
        gateway = PaymentGateway()
        for call in (
            lambda: gateway.create_order(self.payment),
            lambda: gateway.verify(self.payment, {}),
            lambda: gateway.verify_webhook(b"", ""),
            lambda: gateway.parse_webhook({}),
            lambda: gateway.fetch_order_payments("x"),
            lambda: gateway.refund(self.payment, 1, "x"),
        ):
            self.assertRaises(NotImplementedError, call)
        self.assertEqual(gateway.payment_id({}), "")
        self.assertEqual(gateway.checkout_data(self.payment), {})

    @override_settings(**KEYS)
    def test_razorpay_window_gets_the_order_and_the_buyer(self):
        gateway = RazorpayGateway()
        data = gateway.checkout_data(self.payment)
        self.assertEqual(
            (data["key"], data["order_id"], data["amount"], data["currency"]),
            ("key", "order_1", 118000, "INR"),
        )
        self.assertEqual(data["prefill"]["email"], self.member.user.email)
        self.assertEqual(data["prefill"]["method"], "upi")
        self.assertNotIn("secret", str(data))
        self.assertEqual(gateway.payment_id({"razorpay_payment_id": "pay_7"}), "pay_7")
        nobody = Payment(amount=100, method="CARD", gateway_order_id="order_2")
        self.assertEqual(gateway.checkout_data(nobody)["prefill"]["name"], "")

    def test_razorpay_without_keys_or_connection(self):
        with override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET=""):
            with self.assertRaisesMessage(GatewayError, "keys are missing"):
                RazorpayGateway().create_order(self.payment)
        down = urllib.error.URLError("no network")
        with (
            override_settings(**KEYS),
            mock.patch(
                "apps.billing.gateways.urllib.request.urlopen", side_effect=down
            ),
            self.assertRaisesMessage(GatewayError, "did not accept"),
        ):
            RazorpayGateway().create_order(self.payment)


class BillingRuleTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.member = make_member()
        self.plan = make_plan(price=1000, max_members=3)
        self.client.force_login(self.member.user)
        field = Invoice._meta.get_field("pdf")
        patcher = mock.patch.object(field, "storage", InMemoryStorage())
        patcher.start()
        self.addCleanup(patcher.stop)

    def refused(self, text):
        return self.assertRaisesMessage(ValidationError, text)

    def freeze(self, membership, **fields):
        for name, value in fields.items():
            setattr(membership, name, value)
        membership.save()

    # Models

    def test_freeze_rules(self):
        membership = give_membership(self.member, self.plan)
        used = membership.freeze_days_used
        membership.unfreeze()
        self.assertEqual(
            (membership.status, membership.freeze_days_used), ("ACTIVE", used)
        )
        membership.freeze(self.today, 5)
        with self.assertRaisesMessage(ValueError, "Only an active membership"):
            membership.freeze(self.today, 5)
        form = FreezeForm(
            {"start_date": self.today - timedelta(days=1), "days": 3},
            subscription=membership,
        )
        self.assertIn("today or later", form_error(form, "start_date"))
        late = membership.end_date + timedelta(days=2)
        form = FreezeForm({"start_date": late, "days": 3}, subscription=membership)
        self.assertIn("ended by then", form_error(form, "start_date"))

    def test_coupon_and_credits_run_out_by_date(self):
        coupon = make_coupon(valid_to=self.today - timedelta(days=1))
        coupon.valid_from = self.today - timedelta(days=9)
        self.assertFalse(coupon.is_valid())
        wallet = CreditWallet(
            member=self.member, balance=5, expires_on=self.today - timedelta(days=1)
        )
        self.assertEqual(wallet.available(), 0)

    # Paying

    def payment(self, **fields):
        defaults = {"member": self.member, "amount": 500, "method": "UPI"}
        return Payment.objects.create(**{**defaults, **fields})

    def test_payments_that_cannot_be_paid_online(self):
        old = self.payment()
        Payment.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=3)
        )
        old.refresh_from_db()
        ended = make_coupon(code="OLD", valid_to=self.today - timedelta(days=1))
        for payment, text in (
            (self.payment(method="CASH"), "front desk"),
            (old, "more than a day old"),
            (self.payment(coupon=ended), "coupon has ended"),
            (self.payment(), ""),
        ):
            self.assertIn(text, services._why_not_payable(payment))
            self.assertEqual(bool(services._why_not_payable(payment)), bool(text))

    def test_pay_page_of_a_refunded_or_moved_payment(self):
        request = self.client.get("/billing/").wsgi_request
        request.user = self.member.user
        refunded = self.payment(status="REFUNDED")
        answer = services.payment_page(request, refunded)
        self.assertEqual(answer.url, reverse("billing:success", args=[refunded.pk]))
        self.assertEqual(
            services.payment_page(request, self.payment(method="CASH")).url,
            reverse("billing:plans"),
        )
        # Opened with another provider before: a new order is made for this one.
        moved = self.payment(gateway="razorpay", gateway_order_id="order_9")
        self.assertEqual(services.payment_page(request, moved).status_code, 200)
        moved.refresh_from_db()
        self.assertEqual(moved.gateway, "dummy")
        self.assertNotEqual(moved.gateway_order_id, "order_9")

    def test_who_sees_which_payments(self):
        self.payment()
        for role, seen in (("ADMIN", 1), ("TRAINER", 0), ("FRONT_DESK", 0)):
            found = services.payments_for(make_user(role))
            self.assertEqual(found.count(), seen, role)
        self.assertRaises(Http404, services.desk_member, make_user("ADMIN"), "GF-NONE")

    def test_invoice_shows_the_gst_number(self):
        site = SiteSetting.load()
        site.gst_number = "29ABCDE1234F1Z5"
        site.save()
        payment = services.start_membership(
            self.member, self.plan, self.member.branch, self.today
        )
        with mock.patch("reportlab.platypus.Paragraph", wraps=Paragraph) as text:
            pay(payment)
            services.render_invoice_pdf(payment.invoice)
        self.assertIn("29ABCDE1234F1Z5", str(text.call_args_list))

    # Memberships

    def test_start_dates(self):
        give_membership(self.member, self.plan)
        with self.refused("The earliest start is"):
            services.start_membership(
                self.member, self.plan, self.member.branch, self.today
            )
        far = self.today + timedelta(days=800)
        form = CheckoutForm({"start_date": far}, member=self.member)
        self.assertTrue(form_error(form, "start_date"))

    def test_member_without_a_branch_gets_the_one_of_the_plan(self):
        branch, self.member.branch = self.member.branch, None
        self.member.save()
        pay(services.start_membership(self.member, self.plan, branch, self.today))
        self.member.refresh_from_db()
        self.assertEqual(self.member.branch, branch)

    def test_cancelled_membership_says_so(self):
        give_membership(self.member, self.plan, status="CANCELLED")
        with self.refused("This membership was cancelled"):
            services.membership_for(self.member)

    def test_freezing_frees_classes_the_plan_paid_for(self):
        membership = give_membership(self.member, self.plan)
        booking = book_class(make_session(self.member.branch), self.member)
        services.freeze_membership(membership, self.today, 10)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")

    def test_shared_plan_rules(self):
        membership = give_membership(self.member, self.plan)
        friend, other = make_member(self.member.branch), make_member(self.member.branch)
        services.add_covered_member(membership, friend.user.email)
        with self.refused("Take the other people off"):
            services.check_transfer(membership, other.user.email)
        services.freeze_membership(membership, self.today, 5)
        with self.refused("not frozen"):
            services.check_transfer(membership, other.user.email)
        self.freeze(membership, status="EXPIRED")
        with self.refused("Only the payer of a running plan"):
            services.add_covered_member(membership, other.user.email)

    def test_transfer_that_became_impossible_is_reported(self):
        manager = make_user("BRANCH_MANAGER", home_branch=self.member.branch)
        membership = give_membership(self.member, self.plan)
        target, third = make_member(), make_member()
        transfer = services.request_transfer(membership, target.user.email)
        give_membership(target, self.plan)
        pay(transfer.payment)
        membership.refresh_from_db()
        self.assertEqual(membership.member, self.member)
        self.assertFalse(transfer.approve())
        refund = transfer.payment.refunds.get()
        self.assertEqual(
            (refund.reason, refund.amount), ("TRANSFER_FAILED", transfer.payment.amount)
        )
        self.assertTrue(
            manager.notifications.filter(title__startswith="Refund to decide").exists()
        )
        transfer = services.request_transfer(membership, third.user.email)
        Subscription.objects.filter(pk=membership.pk).update(member=make_member())
        transfer.refresh_from_db()
        self.assertFalse(services.complete_transfer(transfer))

    def test_renewals_only_for_those_who_asked(self):
        soon = self.today + timedelta(days=3)
        give_membership(self.member, self.plan, end_date=soon, auto_renew=False)
        self.assertEqual(services.prepare_renewals(), 0)

    # Pages

    def test_membership_page_explains_what_went_wrong(self):
        url = reverse("billing:subscription")
        membership = give_membership(self.member, self.plan)
        bad = {"action": "add_member", "email": "not an address"}
        self.assertContains(self.client.post(url, bad), "valid email")
        for covered in ("abc", "999999"):
            data = {"action": "remove_member", "covered": covered}
            self.assertEqual(self.client.post(url, data).status_code, 404, covered)
        with mock.patch(
            "apps.billing.services.resume_membership",
            side_effect=ValidationError("Nothing to resume."),
        ):
            answer = self.client.post(url, {"action": "resume"}, follow=True)
        self.assertContains(answer, "Nothing to resume.")
        self.freeze(membership, freeze_days_used=30)
        answer = self.client.get(reverse("billing:freeze"), follow=True)
        self.assertContains(answer, "You have used all your freeze days.")
        self.freeze(membership, status="FROZEN", frozen_from=self.today)
        self.freeze(membership, frozen_until=self.today + timedelta(days=4))
        answer = self.client.get(reverse("billing:transfer"), follow=True)
        self.assertContains(answer, "Your membership is frozen. Resume it first.")

    def test_forms_show_a_problem_found_while_saving(self):
        give_membership(self.member, self.plan)
        error = ValidationError("Something changed.")
        friend = make_member()
        for name, service, data in (
            ("freeze", "freeze_membership", {"start_date": self.today, "days": 2}),
            ("transfer", "request_transfer", {"to_email": friend.user.email}),
        ):
            with mock.patch(f"apps.billing.services.{service}", side_effect=error):
                answer = self.client.post(reverse(f"billing:{name}"), data)
            self.assertContains(answer, "Something changed.", msg_prefix=name)
        buyer = make_member()
        self.client.force_login(buyer.user)
        data = {
            "plan": self.plan.pk,
            "branch": buyer.branch.pk,
            "start_date": self.today,
            "method": "UPI",
        }
        with mock.patch("apps.billing.services.start_membership", side_effect=error):
            answer = self.client.post(reverse("billing:checkout"), data)
        self.assertContains(answer, "Something changed.")

    def test_desk_checkout_needs_a_member(self):
        self.client.force_login(make_user("FRONT_DESK", home_branch=self.member.branch))
        answer = self.client.post(reverse("billing:checkout"), {})
        self.assertRedirects(answer, reverse("billing:checkout"))

    def test_a_prepared_renewal_is_replaced_by_its_checkout(self):
        end = self.today + timedelta(days=3)
        old = give_membership(self.member, self.plan, end_date=end, auto_renew=True)
        self.assertEqual(services.prepare_renewals(), 1)
        waiting = self.member.subscriptions.get(status="PENDING")
        url = f"{reverse('billing:checkout')}?renew={waiting.pk}"
        page = self.client.get(url)
        self.assertEqual(page.context["form"].initial["plan"], old.plan)
        data = {
            "plan": self.plan.pk,
            "branch": self.member.branch.pk,
            "start_date": waiting.start_date,
            "method": "UPI",
        }
        self.assertEqual(self.client.post(url, data).status_code, 200)
        pending = self.member.subscriptions.filter(status="PENDING")
        self.assertEqual(pending.count(), 1)
        self.assertNotIn(waiting, pending)

    def test_paying_through_the_normal_checkout_drops_the_prepared_renewal(self):
        end = self.today + timedelta(days=3)
        give_membership(self.member, self.plan, end_date=end, auto_renew=True)
        services.prepare_renewals()
        payment = services.start_membership(
            self.member, self.plan, self.member.branch, end + timedelta(days=1)
        )
        page = reverse("billing:subscription")
        self.assertEqual(len(self.client.get(page).context["renewals"]), 1)
        pay(payment)
        self.assertEqual(len(self.client.get(page).context["renewals"]), 0)
        self.assertEqual(self.member.subscriptions.filter(status="ACTIVE").count(), 2)

    def test_one_invoice_per_payment(self):
        payment = services.start_membership(
            self.member, self.plan, self.member.branch, self.today
        )
        pay(payment)
        with self.assertRaises(IntegrityError):
            services._create_invoice(payment)
        self.assertEqual(Invoice.objects.filter(payment=payment).count(), 1)

    def test_transfer_to_someone_who_has_a_plan(self):
        membership = give_membership(self.member, self.plan)
        target = make_member()
        transfer = services.request_transfer(membership, target.user.email)
        blocking = give_membership(target, self.plan)
        self.assertFalse(transfer.approve())
        blocking.delete()
        self.assertTrue(transfer.approve())
        self.assertFalse(transfer.approve(), "A transfer happens only once.")
