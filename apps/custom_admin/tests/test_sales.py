"""The money in the panel: right sums, and no sample sales among them."""

import csv
import io
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.administration.models import AuditLog
from apps.billing.models import Payment, Refund
from apps.core.testing import give_membership, make_branch, make_member, make_plan
from apps.custom_admin import services
from apps.store.models import Order, OrderItem, Product, ProductCategory

from .test_access import make_admin

SALES = reverse("admin:sales")
EXPORT = reverse("admin:report_export", args=["sales"])


def real_member(branch, email="asha@gym.test", **names):
    """Helpers make sample people (@example.com). This one counts as a real person."""
    member = make_member(branch)
    for name, value in {"email": email, **names}.items():
        setattr(member.user, name, value)
    member.user.save()
    return member


def sell(member, amount, purpose="MEMBERSHIP", days_ago=0, **fields):
    values = {"gst_amount": 0, "method": "UPI", "status": "PAID", **fields}
    values.setdefault("gateway", "razorpay")
    return Payment.objects.create(
        member=member,
        branch=member.branch if member else values.pop("branch"),
        purpose=purpose,
        amount=amount,
        paid_at=timezone.now() - timedelta(days=days_ago),
        **values,
    )


def read_csv(answer) -> list[dict]:
    text = b"".join(answer.streaming_content).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


class SalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = make_admin()
        cls.north, cls.south = make_branch(name="North"), make_branch(name="South")
        cls.asha = real_member(cls.north, first_name="Asha", last_name="Rao")
        cls.ravi = real_member(cls.south, "ravi@gym.test", first_name="Ravi")
        cls.sample = make_member(cls.north)
        cls.plan = make_plan(name="Gold year")
        cls.membership = sell(cls.asha, 1180, gst_amount=180)
        give_membership(cls.asha, cls.plan, payment=cls.membership)
        cls.shop = sell(cls.ravi, 500, "STORE", 3, method="CASH")
        category = ProductCategory.objects.create(name="Drinks", slug="drinks")
        shake = Product.objects.create(
            category=category, name="Shake", slug="shake", price=250, mrp=250, stock=9
        )
        order = Order.objects.create(
            member=cls.ravi, payment=cls.shop, pickup_branch=cls.south
        )
        OrderItem.objects.create(order=order, product=shake, quantity=2, price=250)
        sell(cls.sample, 99999, "PT")
        sell(cls.asha, 7000, days_ago=60)
        Payment.objects.create(
            member=cls.asha, purpose="PT", amount=4444, method="UPI", status="CREATED"
        )
        Refund.objects.create(
            payment=cls.membership,
            amount=100,
            reason="Paid too much",
            status="DONE",
            done_at=timezone.now(),
        )

    def setUp(self):
        self.client.force_login(self.boss)

    def figures(self, **query):
        return self.client.get(SALES, query).context

    def test_sums_of_real_sales(self):
        page = self.figures()
        summary = page["summary"]
        self.assertEqual(summary["amount"], 1680)
        self.assertEqual(summary["refunds"], 100)
        self.assertEqual(summary["net"], 1580)
        self.assertEqual(summary["gst"], 180)
        self.assertEqual((summary["count"], summary["average"]), (2, 840))
        self.assertEqual(sum(row["net"] for row in page["rows"]), 1580)
        self.assertEqual(sum(page["chart"]["values"]), 1580)
        self.assertEqual(
            [(row["label"], row["amount"], row["percent"]) for row in page["kinds"]],
            [("Membership", 1180, 70), ("Store order", 500, 30)],
        )

    def test_what_was_sold(self):
        self.assertEqual(
            [
                (row["name"], row["kind"], row["count"], row["amount"])
                for row in self.figures()["items"]
            ],
            [("Gold year", "Membership", 1, 1180), ("Shake", "Store order", 2, 500)],
        )

    def test_each_filter(self):
        today = timezone.localdate()
        cases = (
            ({"branch": self.south.pk}, 500),
            ({"purpose": "MEMBERSHIP"}, 1180),
            ({"method": "CASH"}, 500),
            ({"method": "CASH", "purpose": "MEMBERSHIP"}, 0),
            ({"date_from": today, "date_to": today}, 1180),
            ({"date_from": today - timedelta(days=90)}, 8680),
        )
        for query, amount in cases:
            with self.subTest(query=query):
                page = self.client.get(SALES, query)
                self.assertEqual(page.status_code, 200)
                self.assertEqual(page.context["summary"]["amount"], amount)

    def test_refunds_follow_the_filters(self):
        self.assertEqual(self.figures(method="CASH")["summary"]["refunds"], 0)
        self.assertEqual(self.figures(purpose="MEMBERSHIP")["summary"]["net"], 1080)

    def test_wrong_dates_get_an_answer(self):
        page = self.client.get(
            SALES, {"date_from": "2026-05-02", "date_to": "2026-05-01"}
        )
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["form"].errors)
        self.assertNotIn("summary", page.context)
        page = self.client.get(EXPORT, {"date_from": "nonsense"})
        self.assertRedirects(page, f"{SALES}?date_from=nonsense")

    def test_sample_sales_only_count_after_a_click(self):
        page = self.client.get(SALES)
        self.assertContains(page, "sample accounts and test payments")
        self.assertNotContains(page, "99,999")
        switch = reverse("admin:samples")
        answer = self.client.post(switch, {"show": "1", "next": SALES})
        self.assertRedirects(answer, SALES)
        self.assertEqual(self.figures()["summary"]["amount"], 1680 + 99999)
        self.client.post(switch, {"show": "0"})
        self.assertEqual(self.figures()["summary"]["amount"], 1680)

    def test_test_payments_of_real_people_are_no_real_money(self):
        test = sell(self.asha, 28320, gateway="dummy")
        Refund.objects.create(
            payment=test, amount=20, reason="x", status="DONE", done_at=timezone.now()
        )
        page = self.client.get(SALES)
        self.assertEqual(page.context["summary"]["amount"], 1680)
        self.assertEqual(page.context["summary"]["refunds"], 100)
        self.assertEqual(page.context["sample_sales"], 2)
        self.assertNotContains(page, "28,320")

    def test_sales_without_a_member_count(self):
        sell(None, 50, "STORE", branch=self.north)
        self.assertEqual(self.figures()["summary"]["amount"], 1730)

    def test_the_staff_area_still_counts_everything(self):
        page = self.client.get(reverse("administration:revenue"))
        self.assertContains(page, "1,01,679")

    def test_download_has_the_rows_of_the_page(self):
        rows = read_csv(self.client.get(EXPORT, {"purpose": "MEMBERSHIP"}))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Item"], "Gold year")
        self.assertEqual(rows[0]["Amount"], "1180.00")
        self.assertEqual(
            rows[0]["Paid back so far"], str(self.membership.refunded_amount) + ".00"
        )
        self.assertEqual(rows[0]["Member"], "Asha Rao")
        self.assertEqual(len(read_csv(self.client.get(EXPORT))), 2)
        self.assertTrue(AuditLog.objects.filter(action="EXPORT").exists())
        for name in ("revenue", "nonsense"):
            url = reverse("admin:report_export", args=[name])
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_long_lists_have_pages(self):
        for _ in range(30):
            sell(self.ravi, 10, "GIFT_CARD")
        first = self.figures()["page_obj"]
        self.assertEqual((len(first), first.paginator.count), (25, 32))
        page = self.client.get(SALES, {"page": 2, "purpose": "GIFT_CARD"})
        self.assertEqual(len(page.context["page_obj"]), 5)
        self.assertContains(page, "purpose=GIFT_CARD")

    def test_overview_shows_the_same_money(self):
        cards = {c["key"]: c for c in self.client.get("/admin/").context["cards"]}
        self.assertEqual(set(cards), set(services.CARDS))
        self.assertEqual(cards["days"]["net"], 1580)
        self.assertEqual(cards["days"]["count"], 2)
        self.assertEqual(sum(cards["sold"]["chart"]["values"]), 1680)
        self.assertEqual(sum(cards["months"]["chart"]["values"]), 8580)
        self.assertEqual(
            {p.member for p in cards["latest"]["rows"]}, {self.asha, self.ravi}
        )

    def test_an_empty_gym_shows_zero_and_no_invented_figures(self):
        Refund.objects.all().delete()
        Payment.objects.all().delete()
        page = self.client.get("/admin/")
        self.assertContains(page, "No sales in the last 30 days")
        self.assertNotContains(page, "data-chart")
        self.assertNotContains(page, "sample accounts and test payments")
        self.assertContains(self.client.get(SALES), "No sales with this choice")
        for name in ("attendance", "retention", "payroll"):
            url = reverse(f"admin:report_{name}")
            self.assertEqual(self.client.get(url).status_code, 200)


class SellingTests(TestCase):
    """From the button in the panel to the figure in the panel."""

    def setUp(self):
        self.client.force_login(make_admin())
        self.branch = make_branch()
        self.member = real_member(self.branch, first_name="Asha", last_name="Rao")

    def test_a_payment_cannot_be_typed_in_without_an_invoice(self):
        add = reverse("admin:billing_payment_add")
        self.assertEqual(self.client.get(add).status_code, 403)
        page = self.client.get(reverse("admin:billing_payment_changelist"))
        self.assertContains(page, reverse("store:pos"))
        self.assertContains(page, reverse("billing:plans"))

    def test_a_sale_at_the_counter_shows_up_at_once(self):
        category = ProductCategory.objects.create(name="Drinks", slug="drinks")
        shake = Product.objects.create(
            category=category, name="Shake", slug="shake", price=250, mrp=250, stock=9
        )
        data = {
            "branch": self.branch.pk,
            "member_code": self.member.member_code,
            f"items-{shake.pk}": 2,
            "method": "CASH",
        }
        self.client.post(reverse("store:pos"), data)
        page = self.client.get(SALES)
        self.assertEqual(page.context["summary"]["amount"], 500)
        self.assertEqual(page.context["items"][0]["name"], "Shake")
        self.assertContains(page, "Asha Rao")
        payment = Payment.objects.get()
        change = reverse("admin:billing_payment_change", args=[payment.pk])
        self.assertContains(self.client.get(change), "Invoice")

    def test_a_membership_sold_at_the_desk_shows_up_at_once(self):
        plan = make_plan(name="Gold year", price=12000)
        checkout = reverse("billing:checkout")
        url = f"{checkout}?plan={plan.slug}&member={self.member.member_code}"
        form = self.client.get(url).context["form"]
        data = {name: form[name].value() or "" for name in form.fields}
        data |= {"plan": plan.pk, "branch": self.branch.pk, "method": "CASH"}
        self.client.post(url, data)
        page = self.client.get(SALES)
        self.assertEqual(page.context["summary"]["count"], 1)
        self.assertEqual(page.context["items"][0]["name"], "Gold year")
        self.assertGreaterEqual(page.context["summary"]["amount"], 12000)
