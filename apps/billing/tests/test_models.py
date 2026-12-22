from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from apps.billing import services
from apps.billing.gateways import DummyGateway, GatewayError, RazorpayGateway
from apps.billing.models import (
    ClassPack,
    Coupon,
    CreditWallet,
    Invoice,
    MembershipTransfer,
    Payment,
    Referral,
    Subscription,
)
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
)
from apps.enquiries.models import Enquiry


def make_coupon(**fields):
    today = timezone.localdate()
    defaults = {
        "code": "SAVE10",
        "discount_type": "PERCENT",
        "value": 10,
        "valid_from": today,
        "valid_to": today + timedelta(days=30),
    }
    return Coupon.objects.create(**{**defaults, **fields})


def pay(payment):
    payment.mark_paid("test")
    services.fulfil_payment(payment)
    payment.refresh_from_db()


class BillingModelTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.member = make_member()
        self.plan = make_plan(price=Decimal("10000"), joining_fee=Decimal("500"))

    def join(self, member=None, plan=None, **options):
        member = member or self.member
        return services.start_membership(
            member, plan or self.plan, member.branch, self.today, **options
        )

    # Prices

    def test_quote_adds_joining_fee_coupon_and_gst(self):
        quote = services.quote_plan(self.plan, self.member, make_coupon())
        self.assertEqual(quote.discount, Decimal("1000"))
        self.assertEqual(quote.taxable, Decimal("9500"))
        self.assertEqual(quote.gst, Decimal("1710"))
        self.assertEqual(quote.total, Decimal("11210"))

    def test_joining_fee_is_charged_once(self):
        pay(self.join())
        quote = services.quote_plan(self.plan, self.member)
        self.assertEqual(quote.joining_fee, 0)
        self.assertEqual(quote.total, self.plan.price_with_gst())

    def test_coupon_rules(self):
        make_coupon(code="OLD", valid_to=self.today, valid_from=self.today)
        used = make_coupon(code="USED", max_uses=1, used_count=1)
        self.assertFalse(used.is_valid())
        with self.assertRaises(ValidationError):
            services.find_coupon("used", self.plan)
        with self.assertRaises(ValidationError):
            services.find_coupon("nothing", self.plan)
        only = make_coupon(code="OTHER")
        only.plans.add(make_plan())
        with self.assertRaises(ValidationError):
            services.find_coupon("OTHER", self.plan)
        self.assertEqual(services.find_coupon(" old ", self.plan).code, "OLD")
        flat = make_coupon(code="FLAT", discount_type="FLAT", value=99999)
        self.assertEqual(flat.apply(Decimal(100)), 0)

    # Paying

    def test_paid_membership_starts_with_an_invoice(self):
        coupon = make_coupon()
        payment = self.join(coupon_code="save10")
        self.assertTrue(payment.gateway_order_id.startswith("dummy_"))
        subscription = payment.subscriptions.get()
        self.assertEqual(subscription.status, "PENDING")
        self.assertFalse(self.member.has_active_membership())
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 0)

        pay(payment)
        subscription.refresh_from_db()
        coupon.refresh_from_db()
        self.assertEqual(subscription.status, "ACTIVE")
        self.assertTrue(self.member.has_active_membership())
        self.assertEqual(coupon.used_count, 1)
        invoice = payment.invoice
        self.assertRegex(invoice.number, r"^GF/\d{4}-\d{2}/0001$")
        self.assertEqual(invoice.taxable_amount + invoice.gst_amount, payment.amount)
        self.assertTrue(self.member.user.notifications.exists())

    def test_fulfilling_twice_changes_nothing(self):
        payment = self.join()
        pay(payment)
        end = payment.subscriptions.get().end_date
        services.fulfil_payment(payment)
        self.assertFalse(payment.mark_paid())
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(payment.subscriptions.get().end_date, end)

    def test_unpaid_payment_is_not_fulfilled(self):
        payment = self.join()
        services.fulfil_payment(payment)
        self.assertEqual(payment.subscriptions.get().status, "PENDING")
        self.assertFalse(Invoice.objects.exists())

    def test_coupon_never_counts_past_its_limit(self):
        coupon = make_coupon(max_uses=1)
        first = self.join(coupon_code="SAVE10")
        second = self.join(make_member(), coupon_code="SAVE10")
        pay(first)
        pay(second)
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)
        with self.assertRaises(ValidationError):
            self.join(make_member(), coupon_code="SAVE10")

    def test_free_payment_is_paid_at_once(self):
        make_coupon(code="FREE", value=100)
        plan = make_plan(price=1000)
        payment = self.join(plan=plan, coupon_code="FREE")
        self.assertEqual((payment.amount, payment.status), (0, "PAID"))
        request = RequestFactory().get("/")
        request.user = self.member.user
        response = services.payment_page(request, payment)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.member.has_active_membership())

    def test_late_payment_keeps_the_full_length(self):
        payment = self.join()
        payment.subscriptions.update(
            start_date=self.today - timedelta(days=5), end_date=self.today
        )
        pay(payment)
        subscription = payment.subscriptions.get()
        self.assertEqual(subscription.start_date, self.today)
        self.assertGreater(subscription.days_left(), 360)

    def test_class_pack_fills_the_wallet(self):
        pack = ClassPack.objects.create(name="Flex 8", credits=8, price=1000)
        payment = services.start_pack_purchase(self.member, pack)
        self.assertEqual(payment.amount, Decimal("1180"))
        pay(payment)
        wallet = CreditWallet.objects.get(member=self.member)
        self.assertEqual(wallet.available(), 8)
        self.assertEqual(wallet.expires_on, self.today + timedelta(days=60))
        self.assertTrue(wallet.spend(8))
        self.assertFalse(wallet.spend())

    def test_joining_converts_the_enquiry(self):
        user = self.member.user
        user.phone = "9876543210"
        user.save()
        branch = self.member.branch
        by_phone = Enquiry.objects.create(
            name="A", phone="+91 9876543210".replace(" ", ""), branch=branch
        )
        by_email = Enquiry.objects.create(
            name="A", phone="9000000000", email=user.email.upper(), branch=branch
        )
        other = Enquiry.objects.create(name="B", phone="9000000001", branch=branch)
        pay(self.join())
        for lead, status in ((by_phone, "CONVERTED"), (by_email, "CONVERTED")):
            lead.refresh_from_db()
            self.assertEqual(lead.status, status)
        other.refresh_from_db()
        self.assertEqual(other.status, "NEW")

    def test_referrer_is_rewarded_once(self):
        referrer, friend = make_member(), make_member()
        subscription = give_membership(referrer)
        end = subscription.end_date
        Referral.objects.create(referrer=referrer, referred=self.member)
        pay(self.join())
        self.assertFalse(services.apply_referral_reward(self.member))
        subscription.refresh_from_db()
        self.assertEqual(subscription.end_date, end + timedelta(days=7))
        Referral.objects.create(referrer=self.member, referred=friend)
        self.member.subscriptions.all().delete()
        self.assertTrue(services.apply_referral_reward(friend))
        self.assertEqual(self.member.credit_wallet.available(), 2)

    # Access

    def test_access_scope(self):
        home = self.member.branch
        same_city = make_branch(city=home.city)
        far = make_branch(city="Mumbai")
        for scope, allowed in (
            ("HOME", [home]),
            ("CITY", [home, same_city]),
            ("ALL", [home, same_city, far]),
        ):
            member = make_member(branch=home)
            give_membership(member, make_plan(access_scope=scope))
            for branch in (home, same_city, far):
                with self.subTest(scope=scope, branch=branch.city):
                    if branch in allowed:
                        self.assertTrue(services.membership_for(member, branch))
                    else:
                        with self.assertRaises(ValidationError) as caught:
                            services.membership_for(member, branch)
                        self.assertEqual(caught.exception.code, "scope")

    def test_reason_for_no_access(self):
        def reason():
            with self.assertRaises(ValidationError) as caught:
                services.membership_for(self.member, self.member.branch)
            return caught.exception.code

        self.assertEqual(reason(), "none")
        subscription = give_membership(self.member)
        services.freeze_membership(subscription, self.today, 5)
        self.assertEqual(reason(), "frozen")
        after = self.today + timedelta(days=6)
        self.assertTrue(services.membership_for(self.member, None, after))
        services.resume_membership(subscription)
        self.assertTrue(services.membership_for(self.member, self.member.branch))
        Subscription.objects.update(
            start_date=self.today + timedelta(days=2),
        )
        self.assertEqual(reason(), "not_started")
        Subscription.objects.update(
            start_date=self.today - timedelta(days=9),
            end_date=self.today - timedelta(days=1),
        )
        self.assertEqual(reason(), "expired")

    # Changes

    def test_freeze_moves_the_end_and_resume_gives_days_back(self):
        subscription = give_membership(self.member)
        later = give_membership(
            self.member,
            subscription.plan,
            start_date=subscription.end_date + timedelta(days=1),
            end_date=subscription.end_date + timedelta(days=30),
        )
        end, start_later = subscription.end_date, later.start_date
        services.freeze_membership(subscription, self.today, 10)
        subscription.refresh_from_db()
        later.refresh_from_db()
        self.assertEqual(subscription.end_date, end + timedelta(days=10))
        self.assertEqual(later.start_date, start_later + timedelta(days=10))
        services.resume_membership(subscription)
        subscription.refresh_from_db()
        later.refresh_from_db()
        self.assertEqual(subscription.end_date, end)
        self.assertEqual(subscription.freeze_days_used, 0)
        self.assertEqual(later.start_date, start_later)
        with self.assertRaises(ValidationError):
            services.freeze_membership(subscription, self.today, 31)

    def test_shared_plan(self):
        plan = make_plan(plan_type="COUPLE", max_members=2)
        pay(self.join(plan=plan))
        subscription = self.member.active_subscription()
        partner, third = make_member(), make_member()
        with self.assertRaises(ValidationError):
            services.add_covered_member(subscription, "nobody@example.com")
        covered = services.add_covered_member(subscription, partner.user.email)
        self.assertEqual(covered.payment, subscription.payment)
        self.assertTrue(partner.has_active_membership())
        with self.assertRaises(ValidationError):
            services.add_covered_member(subscription, third.user.email)
        for change in (
            lambda: services.freeze_membership(covered, self.today, 2),
            lambda: services.cancel_membership(covered, "x"),
            lambda: services.request_transfer(covered, third.user.email),
        ):
            with self.assertRaises(ValidationError):
                change()
        services.cancel_membership(subscription, "Moving away")
        self.assertFalse(partner.has_active_membership())

    def test_renewed_shared_plan_keeps_its_people(self):
        plan = make_plan(plan_type="FAMILY", max_members=3, duration_months=1)
        pay(self.join(plan=plan))
        partner = make_member()
        services.add_covered_member(
            self.member.active_subscription(), partner.user.email
        )
        start = services.next_start_date(self.member)
        pay(services.start_membership(self.member, plan, self.member.branch, start))
        self.assertEqual(
            partner.subscriptions.filter(start_date=start, status="ACTIVE").count(), 1
        )

    def test_transfer_moves_after_the_fee(self):
        friend = make_member()
        subscription = give_membership(self.member)
        with self.assertRaises(ValidationError):
            services.request_transfer(subscription, self.member.user.email)
        transfer = services.request_transfer(subscription, friend.user.email)
        self.assertEqual(transfer.payment.amount, Decimal("590"))
        self.assertTrue(self.member.has_active_membership())
        pay(transfer.payment)
        transfer.refresh_from_db()
        subscription.refresh_from_db()
        self.assertEqual(transfer.status, "APPROVED")
        self.assertEqual(subscription.member, friend)
        self.assertTrue(services.is_owner(subscription))
        self.assertFalse(self.member.has_active_membership())

    def test_transfer_that_became_impossible_is_rejected(self):
        friend = make_member()
        subscription = give_membership(self.member)
        transfer = services.request_transfer(subscription, friend.user.email)
        give_membership(friend)
        pay(transfer.payment)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, MembershipTransfer.Status.REJECTED)
        self.assertTrue(self.member.has_active_membership())

    # Gateways and invoices

    @override_settings(
        PAYMENT_GATEWAY="razorpay",
        RAZORPAY_KEY_ID="key",
        RAZORPAY_KEY_SECRET="secret",
    )
    def test_razorpay_signature(self):
        import hashlib
        import hmac

        payment = Payment(gateway="razorpay", gateway_order_id="order_1")
        good = hmac.new(b"secret", b"order_1|pay_1", hashlib.sha256).hexdigest()
        gateway = services.get_gateway()
        self.assertIsInstance(gateway, RazorpayGateway)
        answer = {"razorpay_payment_id": "pay_1", "razorpay_signature": good}
        self.assertTrue(gateway.verify(payment, answer))
        self.assertFalse(
            gateway.verify(payment, {**answer, "razorpay_payment_id": "x"})
        )
        self.assertFalse(gateway.verify(payment, {}))
        with override_settings(RAZORPAY_KEY_SECRET=""):
            self.assertFalse(services.get_gateway().verify(payment, answer))

    @override_settings(RAZORPAY_KEY_ID="key", RAZORPAY_KEY_SECRET="secret")
    def test_razorpay_order_sends_paise(self):
        payment = Payment(pk=7, amount=Decimal("1180.50"))
        with mock.patch("apps.billing.gateways.urllib.request.urlopen") as opened:
            opened.return_value.__enter__.return_value = StringIO('{"id": "order_9"}')
            self.assertEqual(RazorpayGateway().create_order(payment), "order_9")
        request = opened.call_args.args[0]
        self.assertIn(b'"amount": 118050', request.data)
        self.assertTrue(request.get_header("Authorization").startswith("Basic "))

    def test_unreachable_gateway_leaves_an_open_payment(self):
        with (
            mock.patch.object(DummyGateway, "create_order", side_effect=GatewayError),
            self.assertLogs("apps.billing.services", "ERROR"),
        ):
            payment = self.join()
        self.assertEqual((payment.status, payment.gateway_order_id), ("CREATED", ""))

    def test_invoice_pdf_and_gst_halves(self):
        payment = self.join()
        pay(payment)
        invoice = payment.invoice
        invoice.gst_amount = Decimal("10.01")
        self.assertEqual(sum(services.gst_split(invoice)), Decimal("10.01"))
        self.assertTrue(services.render_invoice_pdf(invoice).startswith(b"%PDF"))
        trainer = make_trainer()
        counter = Payment.objects.create(
            purpose="STORE", amount=100, status="PAID", branch=trainer.branch
        )
        bill = Invoice.objects.create(payment=counter, taxable_amount=100, gst_amount=0)
        self.assertTrue(bill.number.endswith("/0002"))
        self.assertTrue(services.render_invoice_pdf(bill).startswith(b"%PDF"))

    # Daily command

    def test_daily_command(self):
        ended = give_membership(make_member(), end_date=self.today - timedelta(days=1))
        thawed = give_membership(
            make_member(),
            status="FROZEN",
            frozen_from=self.today - timedelta(days=3),
            frozen_until=self.today,
        )
        soon = give_membership(
            self.member, end_date=self.today + timedelta(days=5), auto_renew=True
        )
        unpaid = self.join(make_member()).subscriptions.get()
        Subscription.objects.filter(pk=unpaid.pk).update(
            created_at=timezone.now() - timedelta(days=3)
        )
        for _ in range(2):
            call_command("expire_subscriptions", stdout=StringIO())
        for subscription, status in (
            (ended, "EXPIRED"),
            (thawed, "ACTIVE"),
            (soon, "ACTIVE"),
            (unpaid, "CANCELLED"),
        ):
            subscription.refresh_from_db()
            self.assertEqual(subscription.status, status)
        reminder = self.member.user.reminders.get()
        self.assertEqual(reminder.template_key, "membership_ending")
        renewal = self.member.subscriptions.get(status="PENDING")
        self.assertEqual(renewal.start_date, soon.end_date + timedelta(days=1))
