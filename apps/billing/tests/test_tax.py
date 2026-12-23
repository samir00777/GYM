"""GST: registrations per state, invoice numbers, rate changes and whole rupees."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.storage import InMemoryStorage
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.administration.models import AuditLog
from apps.billing import documents, refunds, services
from apps.billing.models import (
    ClassPack,
    CreditNote,
    Invoice,
    MembershipPlan,
    Payment,
    TaxChange,
)
from apps.core import tax
from apps.core.models import SiteSetting, TaxRegistration
from apps.core.testing import form_error, make_member, make_plan, make_user
from apps.members.forms import MemberProfileForm
from apps.store import services as store
from apps.store.models import Product, ProductCategory
from apps.store.tests.test_models import make_product
from apps.training.models import PTPackage

from .test_models import make_coupon, pay


def make_gstin(state="29", pan="AAPFU0939F"):
    """A number with the right form. It belongs to nobody we know."""
    first = f"{state}{pan}1Z"
    return first + tax.gstin_check_digit(first)


def make_registration(state="29", prefix="KA", **fields):
    values = {
        "legal_name": "Sample Fitness Private Limited",
        "gstin": make_gstin(state),
        "state_code": state,
        "address": "1 Sample Road",
        "invoice_prefix": prefix,
        **fields,
    }
    return TaxRegistration.objects.create(**values)


class TaxNumberTests(SimpleTestCase):
    def test_gstin(self):
        tax.validate_gstin("27AAPFU0939F1ZV")  # The usual public example.
        for wrong, text in (
            ("27AAPFU0939F1ZW", "typing mistake"),
            ("27AAPFU0993F1ZV", "typing mistake"),
            ("00AAPFU0939F1ZV", "15 characters"),
            ("27AAPFU0939F1Z", "15 characters"),
            ("27aapfu0939f1zv", "15 characters"),
        ):
            with self.assertRaisesMessage(ValidationError, text):
                tax.validate_gstin(wrong)

    def test_price_from_total(self):
        self.assertEqual(tax.price_from_total(1180, 18), 1000)
        self.assertEqual(tax.price_from_total(999, 5), Decimal("951.43"))
        self.assertEqual(tax.price_from_total(500, 0), 500)

    def test_every_price_gives_a_whole_total_and_the_right_tax(self):
        for rate in (0, 5, 18, 40):
            for price in range(1, 3000, 7):
                quote = services._quote(Decimal(price), Decimal(rate))
                self.assertEqual(quote.total % 1, 0)
                self.assertEqual(quote.taxable + quote.gst, quote.total)
                exact = quote.total - quote.total * 100 / (100 + Decimal(rate))
                self.assertLess(abs(quote.gst - exact), Decimal("0.01"))

    def test_amount_in_words(self):
        for amount, words in (
            (0, "Rupees Zero Only"),
            (15, "Rupees Fifteen Only"),
            (1180, "Rupees One Thousand One Hundred Eighty Only"),
            (28320, "Rupees Twenty Eight Thousand Three Hundred Twenty Only"),
            ("120005.50", "Rupees One Lakh Twenty Thousand Five and Fifty Paise Only"),
            (30000001, "Rupees Three Crore One Only"),
            ("0.07", "Rupees Zero and Seven Paise Only"),
        ):
            self.assertEqual(documents.amount_in_words(amount), words)


class TaxCase(TestCase):
    def setUp(self):
        for document in (Invoice, CreditNote):
            field = document._meta.get_field("pdf")
            patcher = mock.patch.object(field, "storage", InMemoryStorage())
            patcher.start()
            self.addCleanup(patcher.stop)
        self.today = timezone.localdate()
        self.member = make_member()
        self.branch = self.member.branch

    def register(self, **fields):
        registration = make_registration(**fields)
        self.branch.tax_registration = registration
        self.branch.save()
        return registration

    def buy(self, member=None, **plan):
        member = member or self.member
        payment = services.start_membership(
            member,
            make_plan(**{"price": 1000, "joining_fee": 0, **plan}),
            member.branch,
            self.today,
        )
        pay(payment)
        return payment

    def words(self, document):
        from reportlab.platypus import Paragraph, Table

        render = (
            documents.render_invoice_pdf
            if isinstance(document, Invoice)
            else documents.render_credit_note_pdf
        )
        with (
            mock.patch("reportlab.platypus.Paragraph", wraps=Paragraph) as text,
            mock.patch("reportlab.platypus.Table", wraps=Table) as table,
        ):
            self.assertTrue(render(document).startswith(b"%PDF"))
        return f"{text.call_args_list} {table.call_args_list}"


class RegistrationTests(TaxCase):
    def test_each_state_has_its_own_numbers(self):
        self.register()
        other = make_member()
        other.branch.tax_registration = make_registration("27", "MH")
        other.branch.save()
        third = make_member()  # Without a registration, as before.
        friend = make_member(self.branch)
        numbers = [
            self.buy(member).invoice.number
            for member in (self.member, other, friend, third)
        ]
        middle = numbers[0][3:10]
        self.assertEqual(
            numbers,
            [
                f"KA/{middle}/00001",
                f"MH/{middle}/00001",
                f"KA/{middle}/00002",
                f"GF/{middle}/0001",
            ],
        )

    def test_numbers_have_16_characters_at_most(self):
        registration = self.register()
        payment = self.buy()
        year = payment.invoice.number[3:10]
        Invoice.objects.update(number=f"KA/{year}/99998")
        number = registration.next_invoice_number(self.today)
        self.assertEqual((number, len(number)), (f"KA/{year}/99999", 16))
        self.assertEqual(len(registration.next_credit_note_number(self.today)), 16)

    def test_d1_old_year_until_midnight_of_31_march(self):
        registration = self.register()
        payment = self.buy()
        numbers = []
        for minute in (29, 30):  # 23:59 and 0:00 in India.
            payment.paid_at = datetime(2027, 3, 31, 18, minute, tzinfo=UTC)
            invoice = Invoice(payment=payment, registration=registration)
            numbers.append(invoice.generate_number()[:10])
        self.assertEqual(numbers, ["KA/2026-27", "KA/2027-28"])

    def test_registration_that_ended_writes_no_new_invoices(self):
        self.register(is_active=False)
        self.assertTrue(self.buy().invoice.number.startswith("GF/"))

    def test_checks_of_a_registration(self):
        registration = make_registration()
        registration.state_code = "27"
        registration.invoice_prefix = "GF"
        with self.assertRaises(ValidationError) as caught:
            registration.full_clean()
        self.assertEqual(
            set(caught.exception.message_dict), {"state_code", "invoice_prefix"}
        )
        registration.refresh_from_db()
        registration.full_clean()
        self.branch.tax_registration = registration
        self.branch.save()
        self.buy()
        registration.invoice_prefix = "KB"
        with self.assertRaisesMessage(ValidationError, "exist already"):
            registration.full_clean()
        self.assertIn("Karnataka", str(registration))

    def test_invoice_shows_what_the_law_asks_for(self):
        registration = self.register()
        self.member.company_name = "Sample Works"
        self.member.company_gstin = make_gstin("27", "AAACB1234C")
        self.member.save()
        payment = self.buy(sac_or_hsn="1234")
        words = self.words(payment.invoice)
        for text in (
            registration.legal_name,
            registration.gstin,
            registration.address,
            payment.invoice.number,
            "Sample Works",
            self.member.company_gstin,
            "Place of supply: 29 Karnataka",
            "'1234'",
            "CGST (9%)",
            "SGST (9%)",
            "Rupees One Thousand One Hundred Eighty Only",
        ):
            self.assertIn(text, words)
        # Later changes do not reach an old invoice.
        self.member.company_name = "New name"
        self.member.save()
        self.assertNotIn("New name", self.words(payment.invoice))

    def test_union_territory(self):
        self.register(state="04", prefix="CH")
        self.assertIn("UTGST (9%)", self.words(self.buy().invoice))

    # Shop

    def order(self, *lines, **fields):
        order = store.place_order(
            self.member, lines, branch=self.branch, **{"fulfilment": "PICKUP", **fields}
        )
        payment = store.start_payment(order)
        pay(payment)
        return payment

    def test_goods_to_another_state_need_igst(self):
        self.register()
        shaker = make_product(price=1180)
        address = {"fulfilment": "DELIVERY", "address": "1 Sample Road, Pune"}
        far = self.order((shaker, 1), state="27", **address).invoice
        near = self.order((shaker, 1), state="29", **address).invoice
        self.assertEqual(documents.gst_split(far), (0, 0, 180))
        self.assertEqual(documents.gst_split(near), (90, 90, 0))
        self.assertIn("IGST (18%)", self.words(far))
        self.assertIn("Place of supply: 27 Maharashtra", self.words(far))
        self.assertIn("Delivery: 1 Sample Road, Pune", self.words(far))
        refund = refunds.request_refund(far.payment, 118, "OTHER", method="CASH")
        note = refunds.complete_refund(
            refunds.approve_refund(refund, make_user("ADMIN"))
        ).credit_note
        self.assertEqual(documents.gst_split(note), (0, 0, 18))
        self.assertTrue(note.number.startswith("KAC/"))
        self.assertIn(far.number, self.words(note))

    def test_each_product_has_its_line_and_rate(self):
        bar = make_product("Bar", price=105, gst_percent=5, sac_or_hsn="1111")
        shaker = make_product("Shaker", price=590, sac_or_hsn="2222")
        invoice = self.order((bar, 2), (shaker, 1)).invoice
        lines = documents.document_lines(invoice)
        self.assertEqual(
            [
                (line.text, line.code, line.quantity, line.rate, line.taxable, line.gst)
                for line in lines
            ],
            [("Bar", "1111", 2, 5, 200, 10), ("Shaker", "2222", 1, 18, 500, 90)],
        )
        self.assertEqual(sum(line.gst for line in lines), invoice.gst_amount)
        self.assertIn("CGST", self.words(invoice))

    def test_lines_always_add_up(self):
        products = [
            make_product(f"P{rate}", price=price, gst_percent=rate)
            for rate, price in ((5, 99), (18, 149), (0, 77))
        ]
        payment = self.order(*[(product, 3) for product in products])
        refund = refunds.request_refund(payment, 100, "OTHER", method="CASH")
        note = refunds.complete_refund(
            refunds.approve_refund(refund, make_user("ADMIN"))
        ).credit_note
        for document in (payment.invoice, note):
            lines = documents.document_lines(document)
            self.assertEqual(
                (sum(x.taxable for x in lines), sum(x.gst for x in lines)),
                (document.taxable_amount, document.gst_amount),
            )

    def test_other_documents_have_a_line_too(self):
        pack = ClassPack.objects.create(
            name="Eight", credits=8, price=1000, sac_or_hsn="3333"
        )
        payment = services.start_pack_purchase(self.member, pack)
        pay(payment)
        self.assertEqual(documents.document_lines(payment.invoice)[0].code, "3333")
        free = Payment(purpose="GIFT_CARD", amount=0, member=self.member)
        empty = SimpleNamespace(
            taxable_amount=Decimal(0), gst_amount=Decimal(0), payment=free
        )
        self.assertEqual(documents.document_lines(empty)[0].rate, 0)


class TaxChangeTests(TaxCase):
    def test_d1_a_tax_change_changes_new_orders_only(self):
        old = self.buy(name="Monthly", joining_fee=500)
        plan = MembershipPlan.objects.get(name="Monthly")
        before = (old.amount, old.gst_amount, old.invoice.taxable_amount)
        waiting = services.start_membership(
            make_member(self.branch), plan, self.branch, self.today
        )
        services.schedule_tax_change(5, self.today, "MEMBERSHIPS")
        plan.refresh_from_db()
        # 1,000 before tax were 1,180. With 5 percent the member pays 1,050.
        self.assertEqual((plan.price, plan.price_with_gst()), (1000, 1050))
        self.assertEqual(services.quote_plan(plan).total, 1575)
        for payment, amount in ((old, before[0]), (waiting, waiting.amount)):
            payment.refresh_from_db()
            self.assertEqual(payment.amount, amount)
        invoice = Invoice.objects.get(payment=old)
        self.assertEqual((old.gst_amount, invoice.taxable_amount), before[1:])
        self.assertIn("CGST (9%)", self.words(invoice))
        self.assertTrue(
            AuditLog.objects.filter(changes__has_key="gst_percent").exists()
        )

    def test_change_waits_for_its_day(self):
        plan, tomorrow = make_plan(price=999), self.today + timedelta(days=1)
        change = services.schedule_tax_change(5, tomorrow, "MEMBERSHIPS")
        self.assertIsNone(change.applied_at)
        self.assertEqual(services.apply_due_tax_changes(), 0)
        TaxChange.objects.update(valid_from=self.today)
        call_command("send_due_reminders", stdout=StringIO())
        plan.refresh_from_db()
        change.refresh_from_db()
        self.assertEqual((plan.gst_percent, plan.price_with_gst()), (5, 1049))
        self.assertIsNotNone(change.applied_at)
        self.assertFalse(change.apply())
        self.assertEqual(str(change), "5% for Memberships and class packs")

    def test_prices_with_tax_inside(self):
        package = PTPackage.objects.create(title="Ten", sessions_count=10, price=11800)
        services.schedule_tax_change(5, self.today, "TRAINING")
        package.refresh_from_db()
        self.assertEqual((package.price, package.gst_percent), (10500, 5))

    def test_shop_groups_and_the_printed_price(self):
        food, bar = ProductCategory.objects.create(name="Food", slug="food"), "Bar"
        bar = make_product(bar, price=118, category=food, mrp=120)
        shaker = make_product("Shaker", price=590)
        services.schedule_tax_change(40, self.today, "SHOP", category=food)
        bar.refresh_from_db()
        shaker.refresh_from_db()
        # 140 would be above the printed price, which is not allowed.
        self.assertEqual((bar.price, bar.gst_percent), (120, 40))
        self.assertEqual((shaker.price, shaker.gst_percent), (590, 18))
        services.schedule_tax_change(5, self.today, "SHOP")
        self.assertEqual(Product.objects.filter(gst_percent=5).count(), 2)

    def test_open_order_keeps_its_rate(self):
        shaker = make_product(price=1180)
        order = store.place_order(
            self.member, [(shaker, 1)], fulfilment="PICKUP", branch=self.branch
        )
        services.schedule_tax_change(5, self.today, "SHOP")
        order.refresh_from_db()
        self.assertEqual(store.included_gst(order), 180)
        order.items.update(gst_percent=None)  # An order from before this column.
        self.assertEqual(order.items.get().gst_rate(), 5)

    def test_wrong_changes(self):
        food = ProductCategory.objects.create(name="Food", slug="food")
        for rate, day, scope, category, text in (
            (5, self.today - timedelta(days=1), "SHOP", None, "today or a later"),
            (5, self.today, "TRAINING", food, "Only the shop"),
            (51, self.today, "SHOP", None, "less than or equal to 50"),
            (5, self.today, "EVERYTHING", None, "not a valid choice"),
        ):
            with self.assertRaisesMessage(ValidationError, text):
                services.schedule_tax_change(rate, day, scope, category=category)
        self.assertFalse(TaxChange.objects.exists())

    def test_admin_site(self):
        boss = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        plan = make_plan(price=1000)
        data = {"scope": "MEMBERSHIPS", "rate": 5, "valid_from": self.today}
        self.client.post(reverse("admin:billing_taxchange_add"), data)
        change = TaxChange.objects.get()
        plan.refresh_from_db()
        self.assertEqual((plan.gst_percent, change.created_by), (5, boss))
        delete = reverse("admin:billing_taxchange_delete", args=[change.pk])
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
        planned = services.schedule_tax_change(18, date(2099, 1, 1), "TRAINING")
        delete = reverse("admin:billing_taxchange_delete", args=[planned.pk])
        self.client.post(delete, {"post": "yes"})
        self.assertFalse(TaxChange.objects.filter(pk=planned.pk).exists())


class TaxPageTests(TaxCase):
    def test_whole_rupees_are_explained(self):
        plan = make_plan(price=1005, joining_fee=0)
        quote = services.quote_plan(plan, None, make_coupon(value=7))
        self.assertEqual((quote.total, quote.total % 1), (1103, 0))
        self.assertEqual(
            quote.price - quote.discount + quote.rounding + quote.gst, quote.total
        )
        self.client.force_login(self.member.user)
        query = {"plan": plan.slug, "coupon_code": "SAVE10"}
        page = self.client.get(reverse("billing:checkout"), query)
        self.assertContains(page, "₹")

    def test_dashboard_warns_until_the_rate_is_confirmed(self):
        boss = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        url = reverse("administration:dashboard")
        self.assertContains(self.client.get(url), "GST rate not confirmed")
        site = SiteSetting.load()
        site.gst_rate_confirmed = True
        site.save()
        self.assertNotContains(self.client.get(url), "GST rate not confirmed")
        self.client.force_login(make_user("BRANCH_MANAGER", home_branch=self.branch))
        site.gst_rate_confirmed = False
        site.save()
        self.assertNotContains(self.client.get(url), "GST rate not confirmed")

    def test_company_of_the_member(self):
        data = {
            "goal": "GET_FIT",
            "experience_level": "BEGINNER",
            "company_name": "Sample Works",
            "company_gstin": "27AAPFU0939F1ZW",
        }
        form = MemberProfileForm(data, instance=self.member)
        self.assertIn("typing mistake", form_error(form, "company_gstin"))
        data["company_gstin"] = " 27aapfu0939f1zv "
        form = MemberProfileForm(data, instance=self.member)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().company_gstin, "27AAPFU0939F1ZV")
        data["company_name"] = ""
        form = MemberProfileForm(data, instance=self.member)
        self.assertIn("name of the company", form_error(form, "company_gstin"))
