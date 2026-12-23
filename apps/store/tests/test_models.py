import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.billing.services import fulfil_payment
from apps.core.testing import make_branch, make_member, make_user
from apps.store import services
from apps.store.models import Cart, GiftCard, Order, Product, ProductCategory


def make_product(name="Shaker", stock=10, price=500, **fields):
    category, _ = ProductCategory.objects.get_or_create(
        name="Accessories", defaults={"slug": "accessories"}
    )
    values = {"category": category, "mrp": price, "slug": name.lower(), **fields}
    return Product.objects.create(name=name, stock=stock, price=price, **values)


def make_card(balance=1000, **fields):
    values = {
        "amount": balance,
        "balance": balance,
        "recipient_email": "friend@example.com",
        "expires_on": timezone.localdate() + timedelta(days=30),
        "is_active": True,
        **fields,
    }
    return GiftCard.objects.create(**values)


class StoreModelTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.shaker = make_product()

    def order(self, *lines, **fields):
        values = {"fulfilment": "PICKUP", "branch": self.member.branch, **fields}
        return services.place_order(self.member, lines or [(self.shaker, 2)], **values)

    def stock(self, product=None):
        return Product.objects.get(pk=(product or self.shaker).pk).stock

    def pay(self, order):
        payment = services.start_payment(order)
        payment.mark_paid()
        fulfil_payment(payment)
        order.refresh_from_db()
        return payment

    def age(self, order, minutes=31):
        Order.objects.filter(pk=order.pk).update(
            created_at=timezone.now() - timedelta(minutes=minutes)
        )

    def test_product_prices(self):
        belt = make_product("Belt", price=1500, mrp=2000)
        self.assertEqual(belt.discount_percent(), 25)
        self.assertEqual(self.shaker.discount_percent(), 0)
        self.assertFalse(make_product("Tee", stock=0).in_stock())

    def test_cart_totals_and_limits(self):
        cart = Cart.objects.create(user=self.member.user)
        item = services.add_to_cart(cart, self.shaker, 2)
        services.add_to_cart(cart, self.shaker, 3)
        self.assertEqual((cart.item_count(), cart.total()), (5, 2500))
        with self.assertRaisesMessage(ValidationError, "Only 10 of Shaker left."):
            services.add_to_cart(cart, self.shaker, 6)
        item.refresh_from_db()
        services.set_quantity(item, 0)
        self.assertEqual(cart.item_count(), 0)

    def test_order_reserves_stock_and_cancel_gives_it_back(self):
        order = self.order()
        self.assertEqual((order.total, self.stock()), (1000, 8))
        self.shaker.price = 900
        self.shaker.save(update_fields=["price"])
        self.assertEqual(order.items.get().line_total(), 1000)
        self.assertTrue(order.cancel())
        self.assertFalse(order.cancel())
        self.assertEqual(self.stock(), 10)

    def test_order_that_cannot_be_filled_changes_nothing(self):
        belt = make_product("Belt", stock=1)
        with self.assertRaisesMessage(ValidationError, "Only 1 of Belt left."):
            self.order((self.shaker, 2), (belt, 2))
        self.assertEqual((self.stock(), self.stock(belt)), (10, 1))
        self.assertFalse(Order.objects.exists())
        with self.assertRaisesMessage(ValidationError, "Choose at least one"):
            self.order((self.shaker, 0))

    def test_unpaid_orders_are_released_after_half_an_hour(self):
        old, fresh, paid = self.order(), self.order(), self.order()
        self.pay(paid)
        self.age(old)
        self.age(fresh, 29)
        self.age(paid, 90)
        self.order((self.shaker, 1))
        for order, status in (
            (old, "CANCELLED"),
            (fresh, "PENDING"),
            (paid, "PAID"),
        ):
            order.refresh_from_db()
            self.assertEqual(order.status, status)
        self.assertEqual(self.stock(), 5)

    def test_paid_order_tells_the_branch_once(self):
        desk = make_user("FRONT_DESK", home_branch=self.member.branch)
        order = self.order()
        payment = self.pay(order)
        self.assertEqual(order.status, "PAID")
        services.complete_order(order)
        fulfil_payment(payment)
        self.assertEqual(desk.notifications.count(), 1)
        self.assertTrue(services.mark_ready(order))
        self.assertFalse(services.mark_ready(order))
        self.assertTrue(services.mark_completed(order))
        order.refresh_from_db()
        self.assertFalse(order.cancel())
        self.assertEqual(self.stock(), 8)

    def test_late_payment_takes_the_stock_again(self):
        order = self.order()
        self.age(order)
        services.release_unpaid_orders()
        self.assertEqual(self.stock(), 10)
        self.pay(order)
        self.assertEqual((order.status, self.stock()), ("PAID", 8))

    def test_late_payment_for_a_sold_out_item_asks_for_a_refund(self):
        manager = make_user("BRANCH_MANAGER", home_branch=self.member.branch)
        order = self.order((self.shaker, 6))
        self.age(order)
        services.release_unpaid_orders()
        Product.objects.update(stock=3)
        self.pay(order)
        self.assertEqual((order.status, self.stock()), ("CANCELLED", 3))
        self.assertTrue(manager.notifications.filter(title__contains="Refund").exists())
        self.assertEqual(order.payment.refunds.get().amount, order.payment.amount)
        self.assertTrue(
            self.member.user.notifications.filter(message__contains="refunds").exists()
        )

    def test_gst_is_part_of_the_price(self):
        order = self.order((make_product("Bar", price=118), 1))
        self.assertEqual(services.included_gst(order), Decimal("18.00"))
        self.assertEqual(services.start_payment(order).gst_amount, 18)

    # Gift cards

    def test_gift_card_pays_a_part(self):
        card = make_card(300)
        order = self.order(gift_card=card)
        card.refresh_from_db()
        self.assertEqual((card.balance, order.payable()), (0, 700))
        self.assertEqual(services.start_payment(order).amount, 700)
        order.cancel()
        card.refresh_from_db()
        self.assertEqual(card.balance, 300)

    def test_gift_card_pays_all(self):
        card = make_card(5000)
        order = self.order(gift_card=card)
        payment = services.start_payment(order)
        self.assertEqual((payment.amount, payment.status), (0, "PAID"))
        fulfil_payment(payment)
        order.refresh_from_db()
        card.refresh_from_db()
        self.assertEqual((order.status, card.balance), ("PAID", 4000))

    def test_late_payment_needs_the_gift_card_again(self):
        card = make_card(300)
        order = self.order(gift_card=card)
        payment = services.start_payment(order)
        order.cancel()
        card.refresh_from_db()
        card.redeem(200)
        payment.mark_paid()
        fulfil_payment(payment)
        order.refresh_from_db()
        card.refresh_from_db()
        self.assertEqual((order.status, card.balance), ("CANCELLED", 100))
        self.assertEqual(self.stock(), 10)

    def test_card_that_cannot_pay(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        for fields in ({"expires_on": yesterday}, {"is_active": False}):
            card = make_card(**fields)
            self.assertEqual(card.redeem(10), 0)
            self.assertIsNone(services.find_gift_card(card.code))
            with self.assertRaises(ValidationError):
                self.order(gift_card=card)
        self.assertEqual(self.stock(), 10)
        good = make_card()
        self.assertEqual(services.find_gift_card(f" {good.code.lower()} "), good)

    def test_bought_card_is_switched_on_and_mailed_once(self):
        payment = services.buy_gift_card(
            self.member.user, Decimal(1000), "friend@example.com"
        )
        card = payment.gift_card
        self.assertFalse(card.is_active)
        payment.mark_paid()
        with (
            # The invoice mail saves a PDF.
            tempfile.TemporaryDirectory() as folder,
            override_settings(PRIVATE_MEDIA_ROOT=folder),
            self.captureOnCommitCallbacks(execute=True),
        ):
            fulfil_payment(payment)
            services.activate_gift_card(card)
        card.refresh_from_db()
        self.assertTrue(card.is_active)
        sent = [m for m in mail.outbox if m.to == ["friend@example.com"]]
        self.assertEqual(len(sent), 1)
        self.assertIn(card.code, sent[0].body)

    # Cafe

    def test_opening_hours(self):
        day = timezone.localtime() + timedelta(days=1)
        hours = {str(day.weekday()): ["06:00", "22:00"]}
        branch = make_branch(is_24x7=False, opening_hours=hours)
        for hour, is_open in ((5, False), (6, True), (21, True), (22, False)):
            moment = day.replace(hour=hour, minute=0)
            self.assertEqual(services.is_open_at(branch, moment), is_open)
        self.assertFalse(services.is_open_at(branch, day + timedelta(days=1)))
        self.assertTrue(services.is_open_at(make_branch(), day))
