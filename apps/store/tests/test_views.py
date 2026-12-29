from datetime import timedelta

from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import (
    PASSWORD,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)
from apps.members.models import GuardianConsent
from apps.store.middleware import CartCountMiddleware
from apps.store.models import Cart, GiftCard, Order, ProductCategory

from .test_models import make_card, make_product

HTMX = {"HX-Request": "true"}


def url(name, *args):
    return reverse(f"store:{name}", args=args)


def soon(**delta):
    moment = timezone.localtime() + timedelta(**delta)
    return moment.strftime("%Y-%m-%dT%H:%M")


class StoreViewTests(TestCase):
    def setUp(self):
        self.branch = make_branch()
        self.member = make_member(self.branch)
        self.shaker = make_product()
        self.pickup = {
            "fulfilment": "PICKUP",
            "branch": self.branch.pk,
            "method": "UPI",
        }

    def login(self, who=None):
        self.client.force_login(who or self.member.user)

    def fill_cart(self, quantity=2, product=None):
        data = {"product": (product or self.shaker).pk, "quantity": quantity}
        return self.client.post(url("add_to_cart"), data)

    def test_login_and_role_are_checked(self):
        for name in ("checkout", "orders", "cafe", "gift_card", "pos"):
            response = self.client.get(url(name))
            self.assertRedirects(
                response,
                f"{reverse('accounts:login')}?next={url(name)}",
                fetch_redirect_response=False,
            )
        for user, names in (
            (self.member.user, ("pos",)),
            (make_trainer().user, ("cart", "checkout", "orders", "cafe", "pos")),
            (make_user("FRONT_DESK"), ("cart", "checkout", "cafe", "gift_card")),
        ):
            self.login(user)
            for name in names:
                self.assertEqual(self.client.get(url(name)).status_code, 403, name)

    def test_every_page_without_data(self):
        self.shaker.delete()
        ProductCategory.objects.all().delete()
        self.assertContains(self.client.get(url("list")), "no products yet")
        self.assertContains(self.client.get(url("cart")), "Your cart is empty.")
        self.login()
        self.assertRedirects(self.client.get(url("checkout")), url("list"))
        for name in ("orders", "cafe", "gift_card"):
            self.assertEqual(self.client.get(url(name)).status_code, 200, name)
        self.login(make_user("ADMIN"))
        for name in ("orders", "pos"):
            self.assertEqual(self.client.get(url(name)).status_code, 200, name)

    # Shop

    def test_product_list_filters(self):
        make_product("Tee", price=900, stock=0)
        make_product("Shake", is_cafe_item=True)
        make_product("Old belt", is_active=False, slug="old-belt")
        response = self.client.get(url("list"), {"sort": "-price"})
        names = [product.name for product in response.context["products"]]
        self.assertEqual(names, ["Tee", "Shaker"])
        response = self.client.get(url("list"), {"in_stock": "on"}, headers=HTMX)
        self.assertNotContains(response, "Tee")
        self.assertNotContains(response, "<html")
        response = self.client.get(url("list"), {"q": "nothing"})
        self.assertContains(response, "No product matches")
        response = self.client.get(url("list"), {"category": "accessories"})
        self.assertContains(response, "Shaker")

    def test_product_page(self):
        make_product("Belt")
        response = self.client.get(self.shaker.get_absolute_url())
        self.assertContains(response, "Belt")
        self.assertContains(response, "Add to cart")
        shake = make_product("Shake", is_cafe_item=True)
        response = self.client.get(shake.get_absolute_url())
        self.assertContains(response, f"{url('cafe')}?product={shake.pk}")
        hidden = make_product("Hidden", is_active=False)
        response = self.client.get(hidden.get_absolute_url())
        self.assertEqual(response.status_code, 404)

    # Cart

    def test_add_to_cart_with_htmx_updates_the_badge(self):
        data = {"product": self.shaker.pk, "quantity": 3}
        response = self.client.post(url("add_to_cart"), data, headers=HTMX)
        self.assertContains(response, '<span class="gf-count">3</span>')
        self.assertIn("Shaker is in your cart", response["HX-Trigger"])
        data["quantity"] = 8
        response = self.client.post(url("add_to_cart"), data, headers=HTMX)
        self.assertIn("Only 10 of Shaker left", response["HX-Trigger"])
        self.assertEqual(Cart.objects.get().item_count(), 3)

    def test_add_to_cart_refuses_bad_input(self):
        shake = make_product("Shake", is_cafe_item=True)
        for product, quantity in (
            (self.shaker.pk, 0),
            (self.shaker.pk, 11),
            (self.shaker.pk, 21),
            (shake.pk, 1),
            (999, 1),
        ):
            data = {"product": product, "quantity": quantity}
            response = self.client.post(url("add_to_cart"), data)
            self.assertEqual(response.status_code, 302)
        self.assertFalse(Cart.objects.exists())
        self.assertEqual(self.client.get(url("add_to_cart")).status_code, 405)

    def test_change_and_remove_a_line(self):
        self.fill_cart()
        item = Cart.objects.get().items.get()
        target = url("update_item", item.pk)
        response = self.client.post(target, {"quantity": 5}, headers=HTMX)
        self.assertContains(response, "₹2,500")
        self.assertContains(response, 'id="cart-badge"')
        response = self.client.post(target, {"quantity": 50}, headers=HTMX)
        self.assertIn("HX-Trigger", response)
        self.assertRedirects(self.client.post(target, {"quantity": "x"}), url("cart"))
        item.refresh_from_db()
        self.assertEqual(item.quantity, 5)
        self.client.logout()
        self.assertEqual(self.client.post(target, {"quantity": 1}).status_code, 404)
        self.login(make_member().user)
        self.assertEqual(self.client.post(target, {"quantity": 0}).status_code, 404)

    def test_visitor_cart_is_merged_at_login(self):
        self.login()
        self.fill_cart(4)
        self.client.logout()
        self.fill_cart(8)
        belt = make_product("Belt")
        self.fill_cart(1, belt)
        self.assertEqual(Cart.objects.count(), 2)
        self.assertTrue(
            self.client.login(username=self.member.user.email, password=PASSWORD)
        )
        cart = Cart.objects.get()
        self.assertEqual(cart.user, self.member.user)
        lines = dict(cart.items.values_list("product__name", "quantity"))
        self.assertEqual(lines, {"Shaker": 10, "Belt": 1})

    def test_cart_shows_what_is_sold_out(self):
        self.login()
        self.fill_cart()
        self.shaker.stock = 1
        self.shaker.save()
        self.assertContains(self.client.get(url("cart")), "Only 1 left.")
        self.assertRedirects(self.client.get(url("checkout")), url("cart"))

    def test_cart_count_middleware(self):
        self.login()
        self.fill_cart(3)
        request = RequestFactory().get("/")
        request.user, request.session = self.member.user, self.client.session
        CartCountMiddleware(lambda request: None)(request)
        self.assertEqual(request.cart_count, 3)

    def test_menu_shows_the_number_on_every_page(self):
        """On a real page, for a visitor and for a member. Trainers have no cart."""
        badge = '<span id="cart-badge"><span class="gf-count">3</span></span>'
        home = reverse("core:home")
        self.assertNotContains(self.client.get(home), badge, html=True)
        self.fill_cart(3)
        self.assertContains(self.client.get(home), badge, html=True)
        self.client.logout()
        self.login()
        self.fill_cart(3)
        self.assertContains(self.client.get(home), badge, html=True)
        self.login(make_trainer().user)
        self.assertNotContains(self.client.get(home), "cart-badge")

    # Checkout

    def test_checkout_for_pick_up(self):
        self.login()
        self.fill_cart()
        self.assertContains(self.client.get(url("checkout")), "₹1,000")
        response = self.client.post(url("checkout"), self.pickup)
        self.assertContains(response, "₹1,000")
        order = Order.objects.get()
        self.assertEqual((order.status, order.pickup_branch), ("PENDING", self.branch))
        self.assertEqual(order.payment.amount, 1000)
        self.assertEqual(Cart.objects.get().item_count(), 0)
        self.shaker.refresh_from_db()
        self.assertEqual(self.shaker.stock, 8)
        self.assertContains(self.client.get(url("orders")), "Pay now")

    def test_checkout_checks_the_address(self):
        self.login()
        self.fill_cart()
        data = {**self.pickup, "fulfilment": "DELIVERY", "address": "100 Feet Road"}
        for pincode in ("", "56003", "056003", "56003a", "5600381"):
            response = self.client.post(url("checkout"), {**data, "pincode": pincode})
            self.assertIn("pincode", response.context["form"].errors, pincode)
        response = self.client.post(
            url("checkout"), {**data, "address": "", "pincode": "560038"}
        )
        self.assertIn("address", response.context["form"].errors)
        response = self.client.post(url("checkout"), {**self.pickup, "branch": ""})
        self.assertIn("branch", response.context["form"].errors)
        self.assertFalse(Order.objects.exists())
        response = self.client.post(url("checkout"), {**data, "pincode": "560038"})
        self.assertIn("state", response.context["form"].errors)
        data["state"] = "29"
        self.client.post(url("checkout"), {**data, "pincode": "560038"})
        self.assertEqual(Order.objects.get().state, "29")
        self.assertEqual(Order.objects.get().pincode, "560038")

    def test_checkout_when_somebody_else_took_the_last_one(self):
        self.login()
        self.fill_cart()
        self.shaker.stock = 1
        self.shaker.save()
        response = self.client.post(url("checkout"), self.pickup)
        self.assertContains(response, "Only 1 of Shaker left.")
        self.assertFalse(Order.objects.exists())
        self.assertEqual(Cart.objects.get().item_count(), 2)

    def test_gift_card_at_the_checkout(self):
        self.login()
        self.fill_cart()
        data = {**self.pickup, "gift_code": "GIFT-WRONG"}
        response = self.client.post(url("checkout"), data)
        self.assertIn("gift_code", response.context["form"].errors)
        card = make_card(5000)
        response = self.client.post(url("checkout"), {**data, "gift_code": card.code})
        order = Order.objects.get()
        self.assertRedirects(
            response,
            reverse("billing:success", args=[order.payment_id]),
            fetch_redirect_response=False,
        )
        self.assertEqual(order.status, "PAID")
        self.assertContains(self.client.get(url("orders")), "Gift card")

    # Cafe and gift cards

    def test_cafe_order(self):
        shake = make_product("Shake", price=200, is_cafe_item=True)
        self.login()
        response = self.client.get(url("cafe"), {"product": shake.pk})
        self.assertContains(response, 'value="1"')
        data = {
            "branch": self.branch.pk,
            f"items-{shake.pk}": 2,
            "pickup_time": soon(hours=2),
            "method": "UPI",
        }
        for changes, field in (
            ({f"items-{shake.pk}": 0}, "items"),
            ({f"items-{shake.pk}": 11}, "items"),
            ({f"items-{shake.pk}": "two"}, "items"),
            ({"pickup_time": soon(minutes=5)}, "pickup_time"),
            ({"pickup_time": soon(days=3)}, "pickup_time"),
            ({"pickup_time": ""}, "pickup_time"),
        ):
            response = self.client.post(url("cafe"), {**data, **changes})
            self.assertIn(field, response.context["form"].errors, changes)
        self.branch.is_24x7 = False
        self.branch.save()
        response = self.client.post(url("cafe"), data)
        self.assertContains(response, "is closed then")
        self.branch.is_24x7 = True
        self.branch.save()
        self.client.post(url("cafe"), data)
        order = Order.objects.get()
        self.assertEqual((order.total, order.fulfilment), (400, "PICKUP"))
        self.assertIsNotNone(order.pickup_time)

    def test_buy_a_gift_card(self):
        self.login()
        data = {"recipient_email": "friend@example.com", "method": "UPI"}
        for amount in ("400", "25100", "1050", "x"):
            response = self.client.post(url("gift_card"), {**data, "amount": amount})
            self.assertIn("amount", response.context["form"].errors, amount)
        self.client.post(url("gift_card"), {**data, "amount": "1000"})
        card = GiftCard.objects.get()
        self.assertFalse(card.is_active)
        self.assertNotContains(self.client.get(url("gift_card")), card.code)
        GiftCard.objects.update(is_active=True)
        self.assertContains(self.client.get(url("gift_card")), card.code)

    def test_b7_no_gift_card_before_a_parent_was_at_the_front_desk(self):
        user = self.member.user
        user.date_of_birth = timezone.localdate() - timedelta(days=15 * 365)
        user.save()
        GuardianConsent.objects.create(member=self.member, name="Meera Das")
        self.login()
        data = {"recipient_email": "f@example.com", "method": "UPI", "amount": "1000"}
        answer = self.client.post(url("gift_card"), data)
        self.assertContains(answer, "need a parent")
        self.assertFalse(GiftCard.objects.exists())

    # Orders

    def test_member_sees_and_cancels_own_orders_only(self):
        self.login()
        self.fill_cart()
        self.client.post(url("checkout"), self.pickup)
        order = Order.objects.get()
        self.login(make_member(self.branch).user)
        self.assertNotContains(self.client.get(url("orders")), order.number)
        data = {"order": order.pk, "action": "cancel"}
        self.assertEqual(self.client.post(url("orders"), data).status_code, 404)
        self.login()
        self.client.post(url("orders"), {**data, "action": "completed"})
        order.refresh_from_db()
        self.assertEqual(order.status, "PENDING")
        self.client.post(url("orders"), data)
        order.refresh_from_db()
        self.assertEqual(order.status, "CANCELLED")
        response = self.client.get(url("orders"), {"status": "PAID"})
        self.assertContains(response, "No orders with this status.")

    def test_staff_hand_out_orders_of_their_branch(self):
        order = Order.objects.create(
            member=self.member, pickup_branch=self.branch, status="PAID"
        )
        ready = {"order": order.pk, "action": "ready"}
        self.login(make_user("FRONT_DESK", home_branch=make_branch()))
        self.assertNotContains(self.client.get(url("orders")), order.number)
        self.assertEqual(self.client.post(url("orders"), ready).status_code, 404)
        self.login(make_user("FRONT_DESK", home_branch=self.branch))
        self.assertContains(self.client.get(url("orders")), "Mark as ready")
        for action, status in (
            ("ready", "READY"),
            ("completed", "COMPLETED"),
            ("ready", "COMPLETED"),
        ):
            self.client.post(url("orders"), {**ready, "action": action})
            order.refresh_from_db()
            self.assertEqual(order.status, status)
        self.assertEqual(self.member.user.notifications.count(), 1)

    # Point of sale

    def test_cash_sale(self):
        self.login(make_user("FRONT_DESK", home_branch=self.branch))
        self.assertContains(self.client.get(url("pos")), "Shaker")
        data = {f"items-{self.shaker.pk}": 2, "method": "CASH"}
        response = self.client.post(url("pos"), {**data, "member_code": "GF-9"})
        self.assertContains(response, "No member has this code.")
        response = self.client.post(url("pos"), {"method": "CASH"})
        self.assertContains(response, "Choose at least one product.")
        response = self.client.post(url("pos"), data, follow=True)
        self.assertContains(response, "₹1,000 in cash")
        order = Order.objects.get()
        self.assertEqual((order.status, order.member), ("COMPLETED", None))
        self.assertEqual((order.payment.status, order.payment.method), ("PAID", "CASH"))
        self.shaker.refresh_from_db()
        self.assertEqual(self.shaker.stock, 8)
        code = self.member.member_code.lower()
        self.client.post(url("pos"), {**data, "member_code": code})
        self.assertEqual(self.member.orders.count(), 1)

    def test_upi_sale_waits_for_the_payment(self):
        self.login(make_user("FRONT_DESK", home_branch=self.branch))
        data = {f"items-{self.shaker.pk}": 1, "method": "UPI"}
        self.assertContains(self.client.post(url("pos"), data), "₹500")
        self.assertEqual(Order.objects.get().status, "PENDING")

    def test_sale_needs_a_branch(self):
        data = {f"items-{self.shaker.pk}": 1, "method": "CASH"}
        self.login(make_user("FRONT_DESK"))
        response = self.client.post(url("pos"), data)
        self.assertContains(response, "Your account has no branch yet.")
        self.login(make_user("ADMIN"))
        response = self.client.post(url("pos"), data)
        self.assertIn("branch", response.context["form"].errors)
        self.client.post(url("pos"), {**data, "branch": self.branch.pk})
        self.assertEqual(Order.objects.get().pickup_branch, self.branch)
