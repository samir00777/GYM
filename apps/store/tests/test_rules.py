"""Shop rules that need an unusual situation: sold out, paid late, cancelled by staff."""

from decimal import Decimal

from django.contrib.admin.sites import site
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.billing.services import fulfil_payment
from apps.core.testing import form_error, make_member, make_user
from apps.notifications.models import Notification
from apps.store import services
from apps.store.forms import AddToCartForm, ItemsWidget, StoreCheckoutForm
from apps.store.models import Cart, Order, OrderItem

from .test_models import make_card, make_product


class StoreRuleTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.shaker = make_product(stock=5)

    def order(self, quantity=1, fulfilment="PICKUP", **fields):
        fields.setdefault("branch", self.member.branch)
        return services.place_order(
            self.member, [(self.shaker, quantity)], fulfilment=fulfilment, **fields
        )

    def sell_out(self):
        self.shaker.stock = 0
        self.shaker.save()

    def test_sold_out_product_cannot_be_added_or_ordered(self):
        self.client.force_login(self.member.user)
        Cart.objects.create(user=self.member.user).items.create(
            product=self.shaker, quantity=1
        )
        with self.assertRaisesMessage(ValidationError, "at most"):
            make_product("Bands", stock=500)
            self.shaker.stock = 500
            services._check_quantity(self.shaker, 400)
        self.sell_out()
        form = AddToCartForm({"product": self.shaker.pk, "quantity": 1})
        self.assertIn("sold out", form_error(form, "quantity"))
        for check in (services._check_quantity, services.reduce_stock):
            with self.assertRaisesMessage(ValidationError, "sold out"):
                check(self.shaker, 1)
        self.assertContains(
            self.client.get(reverse("store:cart")), "Sold out. Remove it to go on."
        )

    def test_visitor_cart_with_a_sold_out_product_merges_cleanly(self):
        self.client.post(
            reverse("store:add_to_cart"), {"product": self.shaker.pk, "quantity": 2}
        )
        self.sell_out()
        services.merge_carts(self.client.session, self.member.user)
        own = Cart.objects.get(user=self.member.user)
        self.assertEqual(own.items.count(), 0)
        self.assertFalse(Cart.objects.filter(user=None).exists())

    def test_guessing_gift_card_codes_is_stopped(self):
        data = {"fulfilment": "PICKUP", "gift_code": "GUESS-1", "method": "UPI"}
        for number in range(11):
            form = StoreCheckoutForm(data, user=self.member.user)
            text = "not valid" if number < 10 else "Too many wrong codes"
            self.assertIn(text, form_error(form, "gift_code"))

    def test_checkout_needs_a_full_address_and_a_filled_cart(self):
        data = {"fulfilment": "DELIVERY", "address": "Road 1", "method": "UPI"}
        self.assertTrue(
            form_error(StoreCheckoutForm(data, user=self.member.user), "address")
        )
        self.client.force_login(self.member.user)
        url = reverse("store:checkout")
        data = {"fulfilment": "PICKUP", "branch": self.member.branch.pk}
        answer = self.client.post(url, {**data, "method": "UPI"}, follow=True)
        self.assertContains(answer, "empty")
        self.assertEqual(Order.objects.count(), 0)

    def test_free_order_has_no_gst(self):
        self.assertEqual(services.included_gst(Order(total=0)), Decimal(0))

    def test_order_paid_after_it_was_cancelled_comes_back(self):
        card = make_card(balance=200)
        order = self.order(gift_card=card)
        services.start_payment(order)
        order.cancel()
        card.refresh_from_db()
        self.assertEqual(card.balance, 200)
        order.payment.mark_paid("late")
        fulfil_payment(order.payment)
        order.refresh_from_db()
        card.refresh_from_db()
        self.shaker.refresh_from_db()
        self.assertEqual((order.status, order.gift_card_amount), ("PAID", 200))
        self.assertEqual((card.balance, self.shaker.stock), (0, 4))

    def test_order_without_a_branch_is_told_to_the_admins(self):
        admin = make_user("ADMIN")
        order = self.order(fulfilment="DELIVERY", address="100 Feet Road", branch=None)
        services._tell_staff(order, "New order", "Pack it")
        self.assertTrue(Notification.objects.filter(user=admin).exists())

    def test_only_open_orders_are_cancelled_and_only_paid_ones_handed_over(self):
        self.client.force_login(self.member.user)
        url, order = reverse("store:orders"), self.order()
        Order.objects.filter(pk=order.pk).update(status="PAID")
        data = {"order": order.pk, "action": "cancel"}
        answer = self.client.post(url, data, follow=True)
        self.assertContains(answer, "Only an order that is not paid yet")
        Order.objects.filter(pk=order.pk).update(status="PENDING")
        self.client.force_login(make_user("FRONT_DESK", home_branch=self.member.branch))
        data = {"order": order.pk, "action": "completed"}
        answer = self.client.post(url, data, follow=True)
        self.assertContains(answer, "Only a paid order can be handed over.")

    def test_counter_sale_that_empties_the_shelf_first(self):
        desk = make_user("FRONT_DESK", home_branch=self.member.branch)
        self.client.force_login(desk)
        page = self.client.get(reverse("store:pos"))
        self.assertContains(page, self.shaker.name)
        data = {
            "member_code": self.member.member_code,
            "member": self.member.member_code,
            "branch": self.member.branch.pk,
            "method": "CASH",
            f"items-{self.shaker.pk}": 4,
        }
        from unittest import mock

        error = ValidationError("Only 1 of Shaker left.")
        with mock.patch("apps.store.services.place_order", side_effect=error):
            answer = self.client.post(reverse("store:pos"), data)
        self.assertContains(answer, "Only 1 of Shaker left.")

    def test_staff_cancel_orders_in_the_admin_site(self):
        boss = make_user("ADMIN", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        order = self.order(quantity=2)
        services.start_payment(order)
        order.payment.mark_paid("x")
        fulfil_payment(order.payment)
        data = {"action": "cancel_orders", "_selected_action": [order.pk]}
        answer = self.client.post(
            reverse("admin:store_order_changelist"), data, follow=True
        )
        self.assertContains(answer, "1 orders cancelled.")
        self.assertContains(answer, f"refund was requested for: {order.number}")
        self.assertEqual(order.payment.refunds.get().requested_by, boss)
        self.shaker.refresh_from_db()
        self.assertEqual(self.shaker.stock, 5)
        inline = site._registry[Order].inlines[0](Order, site)
        self.assertEqual(inline.model, OrderItem)
        self.assertFalse(inline.has_add_permission(None))

    def test_items_widget(self):
        widget = ItemsWidget()
        self.assertTrue(widget.value_omitted_from_data({"other": 1}, {}, "items"))
        self.assertFalse(widget.value_omitted_from_data({"items-3": 1}, {}, "items"))
        self.assertEqual(widget.id_for_label("id_items"), "")
