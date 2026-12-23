from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.files.storage import InMemoryStorage
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.billing import services
from apps.billing.models import (
    ClassPack,
    Coupon,
    Invoice,
    MembershipPlan,
    Payment,
    Referral,
)
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_plan,
    make_user,
)


class BillingViewTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.branch = self.member.branch
        self.plan = make_plan(price=1000, joining_fee=0)
        self.pack = ClassPack.objects.create(name="Flex 8", credits=8, price=1000)
        self.client.force_login(self.member.user)
        # Invoices are stored in the private folder; tests keep them in memory.
        field = Invoice._meta.get_field("pdf")
        patcher = mock.patch.object(field, "storage", InMemoryStorage())
        patcher.start()
        self.addCleanup(patcher.stop)

    def checkout(self, query="", client=None, **data):
        form = {
            "plan": self.plan.pk,
            "branch": self.branch.pk,
            "start_date": timezone.localdate().isoformat(),
            "coupon_code": "",
            "method": "UPI",
        }
        return (client or self.client).post(
            f"{reverse('billing:checkout')}?{query}", {**form, **data}
        )

    def pay(self, payment):
        return self.client.post(
            reverse("billing:callback"), {"order_id": payment.gateway_order_id}
        )

    # Plans and checkout

    def test_plans_page(self):
        self.client.logout()
        make_plan(name="Short plan", duration_months=1)
        url = reverse("billing:plans")
        response = self.client.get(url)
        self.assertContains(response, self.plan.name)
        self.assertContains(response, "1,180")
        self.assertContains(response, "Flex 8")
        self.assertNotContains(response, "Short plan")
        self.assertContains(self.client.get(url, {"period": "monthly"}), "Short plan")
        MembershipPlan.objects.all().delete()
        ClassPack.objects.all().delete()
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_pages_need_the_right_role(self):
        trainer = make_user("TRAINER")
        payment = Payment.objects.create(member=self.member, purpose="PT", amount=1)
        names = ["checkout", "subscription", "freeze", "transfer", "cancel"]
        urls = [reverse(f"billing:{name}") for name in names]
        urls.append(reverse("billing:success", args=[payment.pk]))
        urls.append(reverse("billing:invoice", args=[1]))
        for url in urls:
            with self.subTest(url=url):
                self.client.logout()
                self.assertRedirects(
                    self.client.get(url),
                    f"{reverse('accounts:login')}?next={url}",
                    fetch_redirect_response=False,
                )
                self.client.force_login(trainer)
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_checkout_page_and_summary(self):
        url = reverse("billing:checkout")
        response = self.client.get(url, {"plan": self.plan.slug})
        self.assertContains(response, "1,180")
        Coupon.objects.create(
            code="SAVE10",
            discount_type="PERCENT",
            value=10,
            valid_from=timezone.localdate(),
            valid_to=timezone.localdate(),
        )
        summary = self.client.get(
            url,
            {"plan": self.plan.pk, "coupon_code": "save10"},
            headers={"HX-Request": "true"},
        )
        self.assertTemplateNotUsed(summary, "base.html")
        self.assertContains(summary, "1,062")
        self.assertContains(self.client.get(url, {"pack": self.pack.pk}), "Flex 8")
        self.assertEqual(self.client.get(url, {"pack": "x"}).status_code, 404)
        self.assertEqual(self.client.get(url, {"renew": "99"}).status_code, 404)
        MembershipPlan.objects.all().delete()
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_checkout_refuses_wrong_input(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        for data in (
            {"start_date": yesterday.isoformat()},
            {"coupon_code": "NOPE"},
            {"method": "CASH"},
            {"plan": 9999},
        ):
            with self.subTest(data=data):
                self.assertTrue(self.checkout(**data).context["form"].errors)
        self.assertFalse(Payment.objects.exists())

    def test_buying_a_plan(self):
        response = self.checkout(amount="1")
        self.assertContains(response, "Test payment, no money is taken")
        payment = Payment.objects.get()
        self.assertEqual(payment.amount, 1180)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.pay(payment)
        self.assertRedirects(response, reverse("billing:success", args=[payment.pk]))
        self.assertTrue(self.member.has_active_membership())
        bill = next(message for message in mail.outbox if message.attachments)
        self.assertEqual(bill.to, [self.member.user.email])
        self.pay(payment)
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(self.member.subscriptions.count(), 1)

    def test_only_the_owner_can_confirm_a_payment(self):
        self.checkout()
        payment = Payment.objects.get()
        self.client.force_login(make_member(branch=self.branch).user)
        self.assertEqual(self.pay(payment).status_code, 404)
        url = reverse("billing:success", args=[payment.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("billing:callback"), {"order_id": ""}).status_code,
            404,
        )
        payment.refresh_from_db()
        self.assertEqual(payment.status, "CREATED")

    def test_failed_payment_can_be_tried_again(self):
        self.checkout()
        payment = Payment.objects.get()
        with mock.patch("apps.billing.gateways.DummyGateway.verify") as verify:
            verify.return_value = False
            response = self.client.post(
                reverse("billing:callback"),
                {"order_id": payment.gateway_order_id},
                follow=True,
            )
        self.assertContains(response, "did not go through")
        payment.refresh_from_db()
        # No proof is not the same as failed: the provider may still report the money.
        self.assertEqual(payment.status, "CREATED")
        self.assertFalse(self.member.has_active_membership())
        self.pay(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "PAID")

    def test_buying_a_pack(self):
        self.client.post(
            f"{reverse('billing:checkout')}?pack={self.pack.pk}", {"method": "CARD"}
        )
        payment = Payment.objects.get()
        self.assertContains(
            self.client.post(
                reverse("billing:callback"),
                {"order_id": payment.gateway_order_id},
                follow=True,
            ),
            "8 class credits",
        )
        self.assertEqual(self.member.credit_wallet.available(), 8)

    # Front desk

    def test_selling_at_the_desk(self):
        desk = make_user("FRONT_DESK", home_branch=self.branch)
        self.client.force_login(desk)
        url = reverse("billing:checkout")
        self.assertContains(self.client.get(url), "Member code")
        query = f"member={self.member.member_code}"
        self.assertContains(self.client.get(f"{url}?{query}"), self.member.member_code)
        response = self.checkout(query, method="CASH")
        payment = Payment.objects.get()
        self.assertRedirects(response, reverse("billing:success", args=[payment.pk]))
        self.assertEqual((payment.status, payment.method), ("PAID", "CASH"))
        self.assertTrue(self.member.has_active_membership())

    def test_desk_cannot_serve_another_branch(self):
        self.client.force_login(make_user("FRONT_DESK", home_branch=make_branch()))
        query = f"member={self.member.member_code}"
        self.assertEqual(self.checkout(query).status_code, 404)
        payment = services.start_pack_purchase(self.member, self.pack)
        self.assertEqual(self.pay(payment).status_code, 404)

    # Membership page

    def test_membership_page(self):
        url = reverse("billing:subscription")
        self.assertEqual(self.client.get(url).status_code, 200)
        friend = make_member()
        Referral.objects.create(referrer=self.member, referred=friend)
        give_membership(self.member, make_plan(plan_type="FAMILY", max_members=4))
        services.settle_cash(
            services.start_pack_purchase(self.member, self.pack, method="CASH")
        )
        response = self.client.get(url)
        self.assertContains(response, f"ref={self.member.referral_code}")
        self.assertContains(response, "GF/")
        self.member.subscriptions.update(
            status="EXPIRED", end_date=timezone.localdate() - timedelta(days=2)
        )
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_membership_actions(self):
        url = reverse("billing:subscription")
        self.assertEqual(self.client.post(url, {"action": "resume"}).status_code, 404)
        subscription = give_membership(
            self.member, make_plan(plan_type="COUPLE", max_members=2)
        )
        partner = make_member()
        response = self.client.post(url, {"action": "add_member", "email": "x@y.zz"})
        self.assertTrue(response.context["covered_form"].errors)
        self.client.post(url, {"action": "add_member", "email": partner.user.email})
        covered = partner.active_subscription()
        self.assertContains(self.client.get(url), partner.user.first_name)
        self.client.post(url, {"action": "remove_member", "covered": covered.pk})
        self.assertFalse(partner.has_active_membership())
        self.client.post(url, {"action": "auto_renew"})
        subscription.refresh_from_db()
        self.assertTrue(subscription.auto_renew)
        services.freeze_membership(subscription, timezone.localdate(), 3)
        self.client.post(url, {"action": "resume"})
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, "ACTIVE")
        self.assertEqual(self.client.post(url, {"action": "x"}).status_code, 404)

    def test_freeze(self):
        url = reverse("billing:freeze")
        self.assertRedirects(self.client.get(url), reverse("billing:subscription"))
        subscription = give_membership(self.member)
        self.assertContains(self.client.get(url), "30 more days")
        today = timezone.localdate()
        response = self.client.post(url, {"start_date": today, "days": 31})
        self.assertTrue(response.context["form"].errors)
        self.client.post(url, {"start_date": today, "days": 5})
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, "FROZEN")
        self.assertContains(self.client.get(reverse("billing:subscription")), "Resume")

    def test_transfer(self):
        url = reverse("billing:transfer")
        give_membership(self.member)
        self.assertContains(self.client.get(url), "590")
        response = self.client.post(url, {"to_email": "nobody@example.com"})
        self.assertTrue(response.context["form"].errors)
        friend = make_member()
        response = self.client.post(url, {"to_email": friend.user.email})
        self.assertContains(response, friend.user.email)
        self.pay(Payment.objects.get())
        self.assertTrue(friend.has_active_membership())
        self.assertFalse(self.member.has_active_membership())

    def test_cancel(self):
        url = reverse("billing:cancel")
        give_membership(self.member)
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {"reason": "Moving"})
        self.assertTrue(response.context["form"].errors)
        self.client.post(url, {"reason": "Moving", "confirm": "on"})
        self.assertFalse(self.member.has_active_membership())

    def test_covered_member_cannot_change_the_plan(self):
        payer = make_member()
        give_membership(self.member, payer=payer.user)
        for name in ("freeze", "transfer", "cancel"):
            response = self.client.get(reverse(f"billing:{name}"), follow=True)
            self.assertContains(response, "Only the person who pays")

    def test_invoice_download(self):
        payment = services.start_pack_purchase(self.member, self.pack, method="CASH")
        services.settle_cash(payment)
        url = reverse("billing:invoice", args=[payment.invoice.pk])
        response = self.client.get(url)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(url).content, response.content)
        self.client.force_login(make_member().user)
        self.assertEqual(self.client.get(url).status_code, 404)
