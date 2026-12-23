"""B5: money goes back with an approval, a credit note and an end of the product."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.storage import InMemoryStorage
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.administration import services as reports
from apps.billing import documents, refunds, services, webhooks
from apps.billing.models import (
    ClassPack,
    CreditNote,
    CreditWallet,
    Invoice,
    Payment,
    Refund,
)
from apps.classes.models import ClassBooking
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_trainer,
    make_user,
)
from apps.store.models import GiftCard, Product
from apps.training.models import PTSession

from .test_webhooks import ASK, KEYS, entity, message, sign

HOOK = "/billing/webhook/razorpay/"


def answer(status="processed", refund_id="rfnd_1", amount=118000):
    return {
        "id": refund_id,
        "payment_id": "pay_1",
        "amount": amount,
        "status": status,
    }


class RefundCase(TestCase):
    def setUp(self):
        for document in (Invoice, CreditNote):
            field = document._meta.get_field("pdf")
            patcher = mock.patch.object(field, "storage", InMemoryStorage())
            patcher.start()
            self.addCleanup(patcher.stop)
        self.today = timezone.localdate()
        self.member = make_member()
        self.branch = self.member.branch
        self.desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.manager = make_user("BRANCH_MANAGER", home_branch=self.branch)
        self.admin = make_user("ADMIN")

    def pay(self, payment, method="UPI", provider_id="pay_1"):
        Payment.objects.filter(pk=payment.pk).update(method=method)
        payment.refresh_from_db()
        payment.mark_paid(provider_id)
        services.fulfil_payment(payment)
        payment.refresh_from_db()
        return payment

    def membership(self, price=1000, days_ago=0, **options):
        """A paid membership; 1,000 rupees are 1,180 with GST."""
        plan = make_plan(price=price, joining_fee=0)
        payment = services.start_membership(self.member, plan, self.branch, self.today)
        self.pay(payment, **options)
        if days_ago:
            start = self.today - timedelta(days=days_ago)
            payment.subscriptions.update(
                start_date=start, end_date=start + timedelta(days=99)
            )
        return payment

    def ask(self, payment, amount=None, by=None, reason="OTHER", **options):
        return refunds.request_refund(
            payment, amount or payment.amount, reason, by or self.desk, **options
        )

    def cash_back(self, payment, amount=None, **options):
        """The whole way in cash, which needs no provider."""
        refund = self.ask(payment, amount, method="CASH", **options)
        return refunds.complete_refund(refunds.approve_refund(refund, self.admin))

    def refused(self, text):
        return self.assertRaisesMessage(ValidationError, text)


class RefundRuleTests(RefundCase):
    # Who decides

    def test_b5_money_never_leaves_before_the_approval(self):
        refund = self.ask(self.membership(), method="CASH")
        with self.refused("This refund is not approved"):
            refunds.complete_refund(refund)
        self.assertFalse(CreditNote.objects.exists())

    def test_b5_nobody_approves_an_own_request(self):
        payment = self.membership()
        for person in (self.manager, self.admin):
            refund = self.ask(payment, 100, by=person)
            with self.refused("Somebody else must decide"):
                refunds.approve_refund(refund, person)
        shopper = make_user("ADMIN")
        type(self.member).objects.filter(pk=self.member.pk).update(user=shopper)
        refund = self.ask(payment, 100)
        with self.refused("Somebody else must decide"):
            refunds.approve_refund(refund, shopper)

    def test_the_front_desk_only_asks(self):
        refund = self.ask(self.membership(), 100, by=self.member.user)
        for decide in (
            lambda: refunds.approve_refund(refund, self.desk),
            lambda: refunds.reject_refund(refund, self.desk, "No"),
        ):
            with self.refused("A manager or an admin decides"):
                decide()

    def test_managers_decide_up_to_their_limit(self):
        payment = self.membership(price=10000)
        small = self.ask(payment, 5000, method="CASH")
        self.assertEqual(refunds.why_not_decide(small, self.manager), "")
        self.assertTrue(self.manager.notifications.filter(title__contains="5,000"))
        # Two small ones together are above the limit as well.
        more = self.ask(payment, 1, method="CASH")
        for refund in (small, more):
            with self.refused("An admin decides about refunds above ₹5,000"):
                refunds.approve_refund(refund, self.manager)
        self.assertTrue(self.admin.notifications.filter(title__contains="Refund"))
        self.assertEqual(refunds.refund_tasks(self.manager), 0)
        self.assertEqual(refunds.refund_tasks(self.admin), 2)
        refunds.approve_refund(more, self.admin)
        self.assertEqual(refunds.refund_tasks(self.desk), 1)

    def test_a_no_needs_a_reason(self):
        refund = self.ask(self.membership(), 100)
        with self.refused("Write one sentence"):
            refunds.reject_refund(refund, self.manager, " ")
        refund = refunds.reject_refund(refund, self.manager, "The month was used.")
        self.assertEqual(refund.status, "REJECTED")
        news = self.member.user.notifications.filter(title="Refund not approved")
        self.assertIn("The month was used.", news.get().message)
        with self.refused("This refund has moved on"):
            refunds.approve_refund(refund, self.manager)
        # The person who asked can take the request back without a reason.
        own = refunds.reject_refund(
            self.ask(refund.payment, 100, by=self.desk), self.desk, ""
        )
        self.assertEqual(own.status, "REJECTED")

    # How much

    def test_d1_refunds_are_never_more_than_the_payment(self):
        payment = self.membership()
        same = Payment.objects.get(pk=payment.pk)  # Two people have the page open.
        self.ask(payment, 700)
        with self.refused("Enter an amount up to ₹480"):
            self.ask(same, 700)
        self.assertEqual(refunds.refundable_amount(same), 480)
        self.ask(same, 480)
        with self.refused("Everything is paid back already"):
            self.ask(payment, 1)

    def test_only_money_that_arrived_goes_back(self):
        plan = make_plan(price=1000, joining_fee=0)
        payment = services.start_membership(self.member, plan, self.branch, self.today)
        with self.refused("Only money that arrived"):
            self.ask(payment)
        self.pay(payment)
        for amount in (0, -5):
            with self.refused("Enter an amount up to"):
                refunds.request_refund(payment, amount, "OTHER", self.desk)
        refund = self.ask(payment, 100)
        Payment.objects.filter(pk=payment.pk).update(status="DISPUTED")
        with self.refused("The bank works on a dispute"):
            refunds.approve_refund(refund, self.manager)

    def test_money_that_went_back_elsewhere_blocks_the_approval(self):
        payment = self.membership()
        refund = self.ask(payment, 1000, method="CASH")
        with self.assertLogs("apps.billing.services", "ERROR"):
            refunds.record_outside_refund(payment, 500, "Sent in the dashboard.")
        with self.refused("Part of this money went back"):
            refunds.approve_refund(refund, self.admin)

    def test_suggestions_are_the_unused_part(self):
        payment = self.membership(price=1000, days_ago=40)
        amount, text = refunds.suggested_refund(payment)
        self.assertEqual((amount, text), (708, "60 of 100 days are not used."))
        payment.subscriptions.get().cancel("x")
        self.assertEqual(refunds.suggested_refund(payment)[0], 0)
        transfer = Payment(member=self.member, amount=500, purpose="TRANSFER")
        transfer.save()
        self.assertEqual(refunds.suggested_refund(transfer)[0], 500)

    # What happens with the product

    def test_membership_ends_today_and_its_bookings_too(self):
        payment = self.membership()
        with mock.patch.object(refunds, "release_class_bookings") as release:
            self.cash_back(payment)
        release.assert_called_once_with(self.member)
        self.assertFalse(self.member.has_active_membership())
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refunded_amount), ("REFUNDED", 1180))

    def test_membership_ends_on_the_chosen_day(self):
        payment = self.membership()
        last_day = self.today + timedelta(days=10)
        self.cash_back(payment, 500, ends_on=last_day)
        membership = payment.subscriptions.get()
        self.assertEqual(
            (membership.end_date, membership.status, membership.auto_renew),
            (last_day, "ACTIVE", False),
        )
        self.cash_back(payment, 100, ends_on=last_day + timedelta(days=5))
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, last_day)

    def test_goodwill_keeps_the_membership(self):
        payment = self.membership()
        self.cash_back(payment, 100, reason="GOODWILL", end_product=False)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "PARTLY_REFUNDED")
        self.assertTrue(self.member.has_active_membership())

    def test_d1_class_pack_with_3_of_8_credits_used(self):
        pack = ClassPack.objects.create(
            name="Eight", credits=8, price=1000, validity_days=60
        )
        payment = self.pay(services.start_pack_purchase(self.member, pack))
        wallet = CreditWallet.objects.get(member=self.member)
        wallet.spend(3)
        amount, text = refunds.suggested_refund(payment)
        self.assertEqual(amount, (payment.amount * 5 / 8).quantize(Decimal("0.01")))
        self.assertEqual(text, "5 of 8 credits are not used.")
        wallet.add(2)  # A present that did not come from this pack.
        wallet.spend(2)
        self.cash_back(payment, amount)
        wallet.refresh_from_db()
        self.assertEqual(wallet.balance, 0)

    def test_personal_training_closes_open_sessions(self):
        from apps.training.tests.test_models import buy

        trainer = make_trainer(self.branch)
        purchase = buy(self.member, trainer)  # Ten sessions for 11,800.
        payment = purchase.payment
        purchase.sessions_used = 4
        purchase.save()
        start = timezone.now() + timedelta(days=2)
        session = PTSession.objects.create(
            purchase=purchase,
            trainer=trainer,
            member=self.member,
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            status="CONFIRMED",
        )
        self.assertEqual(refunds.suggested_refund(payment)[0], 7080)
        self.cash_back(payment, 7080)
        purchase.refresh_from_db()
        session.refresh_from_db()
        self.assertFalse(purchase.is_active())
        self.assertEqual(session.status, "CANCELLED")
        self.assertTrue(trainer.user.notifications.filter(title="Session cancelled"))
        self.assertEqual(refunds.suggested_refund(payment)[0], 0)

    def test_goods_go_back_into_the_stock_only_when_they_are_back(self):
        from apps.store import services as store
        from apps.store.tests.test_models import make_product

        for is_back, stock in ((True, 10), (False, 8)):
            product = make_product(f"Shaker {is_back}")
            order = store.place_order(
                self.member, [(product, 2)], fulfilment="PICKUP", branch=self.branch
            )
            payment = self.pay(store.start_payment(order))
            order.refresh_from_db()
            store.mark_ready(order)
            store.mark_completed(order)
            self.cash_back(payment, end_product=is_back)
            self.assertEqual(Product.objects.get(pk=product.pk).stock, stock)
            order.refresh_from_db()
            self.assertEqual(order.status, "CANCELLED" if is_back else "COMPLETED")

    def test_gift_card_only_when_it_is_unused(self):
        from apps.store.services import buy_gift_card

        cards = []
        for number in range(2):
            payment = buy_gift_card(self.member.user, Decimal(500), "a@example.com")
            self.pay(payment, provider_id=f"pay_{number}")
            cards.append(GiftCard.objects.get(payment=payment))
        cards[0].redeem(50)
        self.assertEqual(refunds.suggested_refund(cards[0].payment)[0], 0)
        with self.refused("The gift card was used already"):
            self.ask(cards[0].payment)
        self.cash_back(cards[1].payment)
        cards[1].refresh_from_db()
        self.assertEqual((cards[1].is_active, cards[1].balance), (False, 0))

    def test_gift_card_used_while_the_request_waits(self):
        from apps.store.services import buy_gift_card

        payment = buy_gift_card(self.member.user, Decimal(500), "a@example.com")
        refund = self.ask(self.pay(payment), method="CASH")
        GiftCard.objects.get(payment=payment).redeem(50)
        with self.refused("used in the meantime"):
            refunds.approve_refund(refund, self.admin)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "REQUESTED")

    def test_shop_credit_is_a_gift_card(self):
        with self.captureOnCommitCallbacks(execute=True):
            refund = refunds.approve_refund(
                self.ask(self.membership(), 300, method="WALLET"), self.manager
            )
        self.assertEqual(refund.status, "DONE")
        card = GiftCard.objects.get(recipient_email=self.member.user.email)
        self.assertEqual((card.balance, card.is_active), (300, True))
        refunds.complete_refund(refund)
        self.assertEqual(GiftCard.objects.count(), 1)

    # Credit notes

    def test_credit_notes_add_up_to_the_invoice(self):
        payment = self.membership(price=999)
        invoice = payment.invoice
        for amount in (333, 333):
            self.cash_back(payment, amount)
        self.cash_back(payment, refunds.refundable_amount(payment))
        notes = list(CreditNote.objects.order_by("number"))
        self.assertEqual(sum(note.gst_amount for note in notes), invoice.gst_amount)
        self.assertEqual(
            sum(note.taxable_amount for note in notes), invoice.taxable_amount
        )
        year = notes[0].number.split("/")[1]
        self.assertEqual(
            [note.number for note in notes],
            [f"GC/{year}/{number:04d}" for number in (1, 2, 3)],
        )
        self.assertEqual(Invoice.objects.get().number, invoice.number)

    def test_d1_no_credit_note_number_is_lost_after_an_error(self):
        payment = self.membership()
        refund = refunds.approve_refund(
            self.ask(payment, 100, method="CASH"), self.manager
        )
        with (
            mock.patch.object(refunds, "_tell_member", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            refunds.complete_refund(refund)
        self.assertFalse(CreditNote.objects.exists())
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.refunded_amount), ("PAID", 0))
        refund = refunds.complete_refund(refund)
        self.assertTrue(refund.credit_note.number.endswith("/0001"))

    def test_d1_numbers_start_again_on_1_april_in_india(self):
        payment = self.membership()
        numbers = []
        for minute in (29, 30):  # 23:59 on 31 March and midnight, Indian time.
            moment = datetime(2027, 3, 31, 18, minute, tzinfo=UTC)
            refund = Refund.objects.create(
                payment=payment, amount=10, reason="OTHER", done_at=moment
            )
            note = CreditNote(refund=refund, invoice=payment.invoice)
            note.taxable_amount, note.gst_amount = 8, 2
            note.save()
            numbers.append(note.number)
        self.assertEqual(numbers, ["GC/2026-27/0001", "GC/2027-28/0001"])

    def test_credit_note_pdf(self):
        from reportlab.platypus import Paragraph

        note = self.cash_back(self.membership(), 118).credit_note
        with mock.patch("reportlab.platypus.Paragraph", wraps=Paragraph) as text:
            pdf = documents.credit_note_pdf(note)
        self.assertTrue(pdf.startswith(b"%PDF"))
        words = str(text.call_args_list)
        self.assertIn(note.number, words)
        self.assertIn(note.invoice.number, words)
        self.assertEqual((note.taxable_amount, note.gst_amount), (100, 18))

    # Reports

    def test_report_shows_gross_refunds_and_net(self):
        payment = self.membership()
        yesterday = timezone.now() - timedelta(days=1)
        Payment.objects.filter(pk=payment.pk).update(paid_at=yesterday)
        self.cash_back(payment, 180)
        start = self.today - timedelta(days=6)
        rows = reports.revenue_by_period(start, self.today, [self.branch.pk])
        found = [(row["amount"], row["refunds"], row["net"]) for row in rows[-2:]]
        self.assertEqual(found, [(1180, 0, 1180), (0, 180, -180)])
        self.assertEqual(reports.net_revenue(start, self.today), 1000)
        self.assertEqual(reports.net_revenue(start, self.today, [make_branch().pk]), 0)
        self.client.force_login(self.manager)
        page = self.client.get(reverse("administration:revenue"))
        for text in ("Left after refunds", "₹1,000", "₹180"):
            self.assertContains(page, text)

    def test_transfer_fee_leaves_the_membership_alone(self):
        self.membership()
        friend = make_member()
        transfer = services.request_transfer(
            self.member.active_subscription(), friend.user.email
        )
        give_membership(friend)
        with self.captureOnCommitCallbacks(execute=True):
            self.pay(transfer.payment, provider_id="pay_2")
        refund = transfer.payment.refunds.get()
        self.assertEqual((refund.requested_by, refund.end_product), (None, False))
        refund.method = "CASH"
        refund.save()
        refunds.complete_refund(refunds.approve_refund(refund, self.manager))
        self.assertTrue(self.member.has_active_membership())
        self.assertIsNone(refunds.request_missing_refund(transfer.payment, "OTHER", ""))

    def test_bookings_are_really_cancelled(self):
        from apps.classes.tests.test_models import make_session

        payment = self.membership()
        session = make_session(self.branch)
        booking = ClassBooking.objects.create(session=session, member=self.member)
        self.cash_back(payment)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")


@override_settings(**KEYS)
class RefundProviderTests(RefundCase):
    """The way back over Razorpay, with its answers and its messages."""

    def setUp(self):
        super().setUp()
        with mock.patch(ASK, return_value={"id": "order_1"}):
            self.payment = self.membership()

    def approve(self, provider_answer, amount=1180):
        refund = self.ask(self.payment, amount)
        with mock.patch(ASK, side_effect=[provider_answer]) as line:
            refund = refunds.approve_refund(refund, self.manager)
        self.line = line
        return refund

    def hook(self, body, event_id="evt_1"):
        import json

        raw = json.dumps(body).encode()
        with self.captureOnCommitCallbacks(execute=True):
            result = self.client.post(
                HOOK,
                raw,
                content_type="application/json",
                headers={
                    "X-Razorpay-Signature": sign("hook", raw),
                    "X-Razorpay-Event-Id": event_id,
                },
            )
        self.assertEqual(result.status_code, 200)
        self.payment.refresh_from_db()

    def test_paid_back_at_once(self):
        refund = self.approve(answer())
        self.assertEqual((refund.status, refund.gateway_refund_id), ("DONE", "rfnd_1"))
        self.assertIn(refund.reference, str(self.line.call_args))
        self.assertEqual(refund.credit_note.gst_amount, 180)

    def test_paid_back_later(self):
        refund = self.approve(answer("pending"))
        self.assertEqual(refund.status, "PROCESSING")
        self.assertFalse(CreditNote.objects.exists())
        self.assertFalse(self.member.has_active_membership())
        for number in (1, 2):  # The provider may say it twice.
            body = message("refund.processed", entity(), refund=answer())
            self.hook(body, f"evt_{number}")
        self.assertEqual(self.payment.status, "REFUNDED")
        self.assertEqual(CreditNote.objects.count(), 1)

    def test_message_comes_before_the_answer(self):
        refund = self.ask(self.payment)

        def faster(*args, **kwargs):
            report = {**answer(), "receipt": refund.reference}
            self.hook(message("refund.processed", entity(), refund=report))
            return answer("pending")

        with mock.patch(ASK, side_effect=faster):
            refund = refunds.approve_refund(refund, self.manager)
        self.assertEqual((refund.status, Refund.objects.count()), ("DONE", 1))

    def test_provider_says_no(self):
        from apps.billing.gateways import GatewayError

        with self.assertLogs("apps.billing.refunds", "ERROR"):
            refund = self.approve(GatewayError("The payment is too old."))
        self.assertEqual(
            (refund.status, refund.error), ("FAILED", "The payment is too old.")
        )
        self.assertTrue(self.manager.notifications.filter(title__startswith="Refund f"))
        self.assertEqual(refunds.refund_tasks(self.manager), 1)
        with mock.patch(ASK, return_value=answer()) as line:
            refund = refunds.try_again(refund, self.manager)
        self.assertEqual(refund.status, "DONE")
        self.assertIn(refund.reference, str(line.call_args))  # Never paid twice.

    def test_refund_fails_days_later_and_is_paid_in_cash(self):
        refund = self.approve(answer("pending"))
        report = answer("failed")
        self.hook(message("refund.failed", entity(), refund=report))
        refund.refresh_from_db()
        self.assertEqual(refund.status, "FAILED")
        with self.assertRaisesMessage(ValidationError, "A manager or an admin"):
            refunds.try_again(refund, self.desk, in_cash=True)
        refund = refunds.try_again(refund, self.manager, in_cash=True)
        self.assertEqual((refund.status, refund.method), ("APPROVED", "CASH"))
        self.assertEqual(refunds.complete_refund(refund).status, "DONE")

    def test_failed_refund_whose_money_is_gone(self):
        refund = self.approve(answer("failed"))
        self.ask(self.payment, 1000)
        with self.refused("Another refund has taken this money"):
            refunds.try_again(refund, self.manager)

    def test_refund_made_in_the_dashboard_of_the_provider(self):
        report = answer(refund_id="rfnd_9", amount=18000)
        with self.assertLogs("apps.billing.services", "ERROR"):
            self.hook(message("refund.processed", entity(), refund=report))
        refund = self.payment.refunds.get()
        self.assertEqual((refund.amount, refund.status), (180, "DONE"))
        self.assertEqual(
            (self.payment.status, self.payment.needs_check), ("PARTLY_REFUNDED", True)
        )
        self.assertTrue(self.member.has_active_membership())
        self.hook(message("refund.processed", entity(), refund=report), "evt_2")
        self.assertEqual(self.payment.refunds.count(), 1)

    def test_approved_but_never_sent(self):
        refund = self.ask(self.payment)
        refund.approve(self.manager)
        self.assertEqual(refunds.send_waiting_refunds(), 0)
        old = timezone.now() - timedelta(minutes=11)
        Refund.objects.update(updated_at=old)
        with mock.patch(ASK, return_value=answer()):
            self.assertEqual(webhooks.reconcile_open_payments()["refunds"], 1)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "DONE")


class RefundPageTests(RefundCase):
    def form_url(self, payment):
        return reverse("billing:refund_request", args=[payment.pk])

    def decide(self, refund, action, **data):
        url = reverse("billing:refund_decide", args=[refund.pk])
        return self.client.post(url, {"action": action, **data}, follow=True)

    def test_from_the_question_of_the_member_to_the_credit_note(self):
        payment = self.membership(days_ago=50)
        self.client.force_login(self.member.user)
        page = self.client.get(reverse("billing:success", args=[payment.pk]))
        self.assertContains(page, self.form_url(payment))
        page = self.client.get(self.form_url(payment))
        self.assertContains(page, "50 of 100 days are not used.")
        self.assertNotContains(page, 'name="amount"')
        # An amount the member adds to the form changes nothing.
        data = {"reason": "MEDICAL", "note": "Knee", "amount": 1180, "method": "CASH"}
        page = self.client.post(self.form_url(payment), data, follow=True)
        self.assertContains(page, "Waits for a decision")
        refund = Refund.objects.get()
        self.assertEqual((refund.amount, refund.method), (590, "ORIGINAL"))

        Refund.objects.update(method="CASH")
        self.client.force_login(self.manager)
        page = self.client.get(reverse("administration:dashboard"))
        self.assertContains(page, "1 refund waits for you")
        self.assertContains(self.client.get(reverse("billing:refunds")), "Knee")
        self.assertContains(self.decide(refund, "approve"), "₹590: Approved.")

        self.client.force_login(self.desk)
        self.assertContains(self.decide(refund, "paid"), "₹590: Paid back.")
        self.assertContains(self.decide(refund, "paid"), "not waiting for cash")
        done = reverse("billing:refunds") + "?show=finished"
        note = CreditNote.objects.get()
        self.assertContains(self.client.get(done), note.number)

        self.client.force_login(self.member.user)
        page = self.client.get(reverse("billing:success", args=[payment.pk]))
        url = reverse("billing:credit_note", args=[note.pk])
        self.assertContains(page, url)
        file = self.client.get(url)
        self.assertEqual(file["Content-Type"], "application/pdf")
        self.client.force_login(make_member().user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_staff_choose_the_amount_and_the_way(self):
        payment = self.membership()
        self.client.force_login(self.desk)
        page = self.client.get(reverse("billing:refunds"), {"payment": payment.pk})
        self.assertRedirects(page, self.form_url(payment))
        number = payment.invoice.number
        page = self.client.get(reverse("billing:refunds"), {"payment": number})
        self.assertRedirects(page, self.form_url(payment))
        page = self.client.get(reverse("billing:refunds"), {"payment": "GF/9"})
        self.assertContains(page, "No payment or invoice has the number GF/9.")
        data = {"amount": 2000, "reason": "OTHER", "method": "CASH", "note": ""}
        data["ends_on"] = self.today - timedelta(days=1)
        page = self.client.post(self.form_url(payment), data)
        self.assertContains(page, "Enter an amount up to ₹1,180.")
        no_reason = self.client.post(self.form_url(payment), {**data, "reason": ""})
        self.assertIn("reason", no_reason.context["form"].errors)
        self.assertContains(page, "Choose today or a later day.")
        data |= {"amount": 200, "ends_on": ""}
        self.client.post(self.form_url(payment), data)
        refund = Refund.objects.get()
        self.assertEqual(
            (refund.amount, refund.end_product, refund.requested_by),
            (200, False, self.desk),
        )
        page = self.client.get(reverse("billing:refunds"))
        self.assertContains(page, "Another person decides about your request.")
        self.assertContains(self.decide(refund, "approve"), "A manager or an admin")
        self.assertContains(self.decide(refund, "reject"), "Not approved.")

    def test_request_that_is_refused_while_the_form_is_open(self):
        payment = self.membership()
        self.client.force_login(self.desk)
        data = {"amount": 100, "reason": "OTHER", "method": "CASH"}
        error = ValidationError("Somebody was faster.")
        with mock.patch.object(refunds, "request_refund", side_effect=error):
            page = self.client.post(self.form_url(payment), data)
        self.assertContains(page, "Somebody was faster.")

    def test_member_cannot_ask_for_what_is_used_up(self):
        payment = self.membership()
        payment.subscriptions.get().cancel("x")
        self.client.force_login(self.member.user)
        page = self.client.get(self.form_url(payment), follow=True)
        self.assertContains(page, "Please talk to the front desk.")
        self.cash_back(payment)
        page = self.client.get(self.form_url(payment), follow=True)
        self.assertContains(page, "Everything is paid back already")

    def test_every_payment_has_a_form(self):
        self.client.force_login(self.admin)
        for purpose in Payment.Purpose.values:
            payment = Payment.objects.create(
                member=self.member, amount=500, purpose=purpose, status="PAID"
            )
            Payment.objects.filter(pk=payment.pk).update(paid_at=timezone.now())
            page = self.client.get(self.form_url(payment))
            self.assertContains(page, "At most ₹500.", msg_prefix=purpose)

    def test_other_branches_and_roles_stay_out(self):
        payment = self.membership()
        refund = self.ask(payment, 100)
        far = make_user("BRANCH_MANAGER", home_branch=make_branch())
        for person, page_status in (
            (far, 404),
            (make_member().user, 404),
            (make_trainer(self.branch).user, 403),
            (make_user("NUTRITIONIST"), 403),
        ):
            self.client.force_login(person)
            url = self.form_url(payment)
            self.assertEqual(self.client.get(url).status_code, page_status, person)
            answer = self.decide(refund, "approve")
            self.assertIn(answer.status_code, (403, 404), person)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "REQUESTED")
        self.client.logout()
        self.assertEqual(self.client.get(self.form_url(payment)).status_code, 302)

    def test_buttons_of_a_refund(self):
        refund = self.ask(self.membership(), 100, by=self.member.user)
        self.client.force_login(self.manager)
        self.assertEqual(self.decide(refund, "dance").status_code, 400)
        self.assertContains(self.decide(refund, "reject"), "Write one sentence")
        Refund.objects.update(status="FAILED", method="ORIGINAL", error="Too old")
        page = self.client.get(reverse("billing:refunds"))
        self.assertContains(page, "Pay in cash")
        self.assertContains(self.decide(refund, "cash"), "₹100: Approved.")
        Refund.objects.update(status="FAILED", method="ORIGINAL")
        self.assertContains(self.decide(refund, "retry"), "₹100: Paid back.")
        second = self.ask(refund.payment, 50, by=self.member.user)
        Refund.objects.filter(pk=second.pk).update(status="PROCESSING")
        self.client.force_login(self.desk)
        self.assertContains(self.decide(second, "paid"), "A manager or an admin")
        self.client.force_login(self.manager)
        self.assertContains(self.decide(second, "paid"), "₹50: Paid back.")

    def test_admin_site_only_shows_refunds(self):
        boss = make_user("ADMIN", is_staff=True, is_superuser=True)
        refund = self.cash_back(self.membership())
        self.client.force_login(boss)
        for name, item in (("refund", refund), ("creditnote", refund.credit_note)):
            url = reverse(f"admin:billing_{name}_change", args=[item.pk])
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.post(url, {}).status_code, 403)
            add = reverse(f"admin:billing_{name}_add")
            self.assertEqual(self.client.get(add).status_code, 403)
        url = reverse("admin:billing_payment_change", args=[refund.payment_id])
        self.assertNotContains(self.client.get(url), 'name="status"')
