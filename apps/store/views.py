import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import (
    DetailView,
    FormView,
    ListView,
    TemplateView,
    View,
)

from apps.core.mixins import (
    HTMXTemplateMixin,
    MemberRequiredMixin,
    RoleRequiredMixin,
    StaffRequiredMixin,
)
from apps.core.utils import format_inr

from . import services
from .forms import (
    SORTS,
    AddToCartForm,
    CafeOrderForm,
    GiftCardForm,
    POSSaleForm,
    ProductFilterForm,
    StoreCheckoutForm,
)
from .models import CartItem, Order, Product


def is_htmx(request) -> bool:
    return bool(request.headers.get("HX-Request"))


def with_toast(response: HttpResponse, text: str) -> HttpResponse:
    response["HX-Trigger"] = json.dumps({"gainz:toast": text})
    return response


def can_shop(user) -> bool:
    """Visitors fill a cart too; they log in as a member to order."""
    return not user.is_authenticated or user.role == "MEMBER"


class ShopperMixin:
    """Trainers and staff buy at the counter, so they have no cart."""

    def dispatch(self, request, *args, **kwargs):
        if not can_shop(request.user):
            raise PermissionDenied("The cart is for members. Buy at the counter.")
        return super().dispatch(request, *args, **kwargs)


# Shop


class ProductListView(HTMXTemplateMixin, ListView):
    template_name = "store/product_list.html"
    partial_template_name = "store/_products.html"
    context_object_name = "products"
    paginate_by = 12

    def get_queryset(self):
        queryset = Product.objects.filter(
            is_active=True, is_cafe_item=False
        ).select_related("category")
        self.filter_form = ProductFilterForm(self.request.GET)
        self.filter_form.is_valid()
        data = self.filter_form.cleaned_data
        if data.get("q"):
            queryset = queryset.filter(
                Q(name__icontains=data["q"]) | Q(description__icontains=data["q"])
            )
        if data.get("category"):
            queryset = queryset.filter(category=data["category"])
        if data.get("in_stock"):
            queryset = queryset.filter(stock__gt=0)
        _, ordering = SORTS[data.get("sort") or "name"]
        return queryset.order_by(*ordering, "pk")

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filter_form=self.filter_form,
            can_shop=can_shop(self.request.user),
            **kwargs,
        )


class ProductDetailView(DetailView):
    template_name = "store/product_detail.html"
    context_object_name = "product"

    def get_queryset(self):
        return Product.objects.filter(is_active=True).select_related("category")

    def get_context_data(self, **kwargs):
        product = self.object
        related = (
            Product.objects.filter(
                category=product.category,
                is_active=True,
                is_cafe_item=product.is_cafe_item,
                stock__gt=0,
            )
            .exclude(pk=product.pk)
            .select_related("category")[:3]
        )
        return super().get_context_data(
            form=AddToCartForm(initial={"product": product}),
            can_shop=can_shop(self.request.user),
            related=related,
            **kwargs,
        )


# Cart


def cart_context(request) -> dict:
    """The cart with a problem text on every line that cannot be ordered as it is."""
    cart = services.find_cart(request)
    items = list(cart.items.select_related("product")) if cart else []
    for item in items:
        product = item.product
        if not product.in_stock():
            item.problem = "Sold out. Remove it to go on."
        elif item.quantity > product.stock:
            item.problem = f"Only {product.stock} left. Lower the number to go on."
        else:
            item.problem = ""
    return {
        "items": items,
        "total": sum(item.subtotal() for item in items),
        "count": sum(item.quantity for item in items),
        "has_problem": any(item.problem for item in items),
    }


class CartView(ShopperMixin, TemplateView):
    template_name = "store/cart.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(**cart_context(self.request), **kwargs)


class AddToCartView(ShopperMixin, FormView):
    """HTMX gets the new cart badge and a toast, others go on to the cart."""

    form_class = AddToCartForm
    http_method_names = ["post"]

    def form_valid(self, form):
        product = form.cleaned_data["product"]
        cart = services.get_or_create_cart(self.request)
        try:
            services.add_to_cart(cart, product, form.cleaned_data["quantity"])
        except ValidationError as error:
            return self.refuse(error.messages[0], product)
        text = f"{product.name} is in your cart."
        if is_htmx(self.request):
            badge = render(
                self.request, "store/_cart_badge.html", {"count": cart.item_count()}
            )
            return with_toast(badge, text)
        messages.success(self.request, text)
        return redirect("store:cart")

    def form_invalid(self, form):
        text = next(iter(form.errors.values()))[0]
        return self.refuse(text, form.cleaned_data.get("product"))

    def refuse(self, text: str, product: Product | None):
        if is_htmx(self.request):
            return with_toast(HttpResponse(), text)
        messages.error(self.request, text)
        return redirect(product or "store:list")


class UpdateCartItemView(ShopperMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        cart = services.find_cart(request)
        item = get_object_or_404(
            CartItem.objects.select_related("product"), pk=pk, cart=cart or 0
        )
        text = request.POST.get("quantity", "").strip()
        problem = ""
        if text.isdecimal():
            try:
                services.set_quantity(item, int(text))
            except ValidationError as error:
                problem = error.messages[0]
        else:
            problem = "Enter a whole number."
        if is_htmx(request):
            response = render(
                request, "store/_cart.html", {**cart_context(request), "oob": True}
            )
            return with_toast(response, problem) if problem else response
        if problem:
            messages.error(request, problem)
        return redirect("store:cart")


# Checkout


class OrderFormMixin(MemberRequiredMixin):
    """For forms that place an order and go on to the pay page."""

    def order_and_pay(self, form):
        from apps.billing.services import payment_page

        try:
            with transaction.atomic():
                order = self.place(form)
                payment = services.start_payment(order, form.cleaned_data["method"])
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        return payment_page(self.request, payment)


class StoreCheckoutView(OrderFormMixin, FormView):
    form_class = StoreCheckoutForm
    template_name = "store/checkout.html"

    def get(self, request, *args, **kwargs):
        cart = cart_context(request)
        if not cart["items"]:
            messages.info(request, "Your cart is empty.")
            return redirect("store:list")
        if cart["has_problem"]:
            messages.error(request, "Something in your cart is not in stock any more.")
            return redirect("store:cart")
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        return {"branch": self.request.user.member_profile.branch_id}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_context_data(self, **kwargs):
        return super().get_context_data(**cart_context(self.request), **kwargs)

    def form_valid(self, form):
        return self.order_and_pay(form)

    def place(self, form) -> Order:
        data, member = form.cleaned_data, self.request.user.member_profile
        cart = services.get_or_create_cart(self.request)
        items = list(cart.items.select_related("product"))
        if not items:
            raise ValidationError("Your cart is empty.")
        order = services.place_order(
            member,
            [(item.product, item.quantity) for item in items],
            fulfilment=data["fulfilment"],
            # The member's own branch packs a delivery.
            branch=data["branch"] or member.branch,
            address=data["address"],
            pincode=data["pincode"],
            state=data["state"],
            gift_card=data["gift_code"],
        )
        cart.items.all().delete()
        return order


class CafePreOrderView(OrderFormMixin, FormView):
    form_class = CafeOrderForm
    template_name = "store/cafe.html"

    def products(self):
        return Product.objects.filter(
            is_active=True, is_cafe_item=True, stock__gt=0
        ).order_by("name")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "products": self.products()}

    def get_initial(self):
        member = self.request.user.member_profile
        chosen = self.request.GET.get("product", "")
        return {
            "branch": member.branch_id,
            "items": {int(chosen): 1} if chosen.isdecimal() else {},
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["has_products"] = bool(context["form"].fields["items"].products)
        return context

    def form_valid(self, form):
        return self.order_and_pay(form)

    def place(self, form) -> Order:
        data = form.cleaned_data
        return services.place_order(
            self.request.user.member_profile,
            data["items"],
            fulfilment=Order.Fulfilment.PICKUP,
            branch=data["branch"],
            pickup_time=data["pickup_time"],
        )


class GiftCardPurchaseView(MemberRequiredMixin, FormView):
    form_class = GiftCardForm
    template_name = "store/gift_card.html"

    def get_context_data(self, **kwargs):
        cards = self.request.user.gift_cards.filter(is_active=True)
        return super().get_context_data(cards=cards, **kwargs)

    def form_valid(self, form):
        from apps.billing.services import payment_page

        data = form.cleaned_data
        try:
            payment = services.buy_gift_card(
                self.request.user,
                data["amount"],
                data["recipient_email"],
                data["method"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        return payment_page(self.request, payment)


# Orders


class OrderListView(RoleRequiredMixin, ListView):
    """A member's own orders, or the orders a branch has to hand out."""

    allowed_roles = ("MEMBER", "FRONT_DESK", "BRANCH_MANAGER", "ADMIN")
    template_name = "store/order_list.html"
    context_object_name = "orders"
    paginate_by = 12

    def get_queryset(self):
        services.release_unpaid_orders()
        queryset = services.orders_for(self.request.user)
        self.status = self.request.GET.get("status", "")
        if self.status in Order.Status.values:
            queryset = queryset.filter(status=self.status)
        else:
            self.status = ""
        return queryset

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            is_staff_view=self.request.user.is_staff_role(),
            statuses=Order.Status.choices,
            status=self.status,
            unpaid_minutes=services.UNPAID_MINUTES,
            **kwargs,
        )

    def post(self, request):
        pk = request.POST.get("order", "")
        order = get_object_or_404(
            services.orders_for(request.user), pk=pk if pk.isdecimal() else 0
        )
        actions = {"ready": self.ready, "completed": self.completed}
        if request.user.role == "MEMBER":
            actions = {"cancel": self.cancel}
        action = actions.get(request.POST.get("action"))
        if action is None:
            messages.error(request, "Nothing was changed.")
        else:
            action(order)
        return redirect(request.get_full_path())

    def cancel(self, order: Order) -> None:
        if order.status == Order.Status.PENDING and order.cancel():
            messages.success(self.request, f"Order {order.number} is cancelled.")
        else:
            messages.error(
                self.request,
                "Only an order that is not paid yet can be cancelled here. Ask the "
                "front desk about a paid one.",
            )

    def ready(self, order: Order) -> None:
        if services.mark_ready(order):
            messages.success(self.request, f"Order {order.number} is ready.")
        else:
            messages.error(self.request, "Only a paid order can be marked as ready.")

    def completed(self, order: Order) -> None:
        if services.mark_completed(order):
            messages.success(self.request, f"Order {order.number} is handed over.")
        else:
            messages.error(self.request, "Only a paid order can be handed over.")


class POSView(StaffRequiredMixin, FormView):
    """Sales at the counter. Cash is paid at once, UPI and card on the pay page."""

    form_class = POSSaleForm
    template_name = "store/pos.html"
    success_url = reverse_lazy("store:pos")

    def get_initial(self):
        return {"branch": self.request.user.home_branch_id}

    def get_form_kwargs(self):
        products = Product.objects.filter(is_active=True, stock__gt=0).order_by(
            "is_cafe_item", "name"
        )
        return {
            **super().get_form_kwargs(),
            "products": products,
            "user": self.request.user,
        }

    def get_context_data(self, **kwargs):
        sales = services.orders_for(self.request.user).filter(
            fulfilment=Order.Fulfilment.COUNTER,
            status=Order.Status.COMPLETED,
            created_at__gte=timezone.localtime().replace(
                hour=0, minute=0, second=0, microsecond=0
            ),
        )
        return super().get_context_data(sales=sales[:5], **kwargs)

    def form_valid(self, form):
        from apps.billing.services import fulfil_payment, payment_page

        data = form.cleaned_data
        try:
            with transaction.atomic():
                order = services.place_order(
                    data["member"],
                    data["items"],
                    fulfilment=Order.Fulfilment.COUNTER,
                    branch=data["branch"],
                )
                payment = services.start_payment(order, data["method"])
                if data["method"] == "CASH":
                    payment.mark_paid()
                    fulfil_payment(payment)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        if data["method"] != "CASH":
            return payment_page(self.request, payment)
        messages.success(
            self.request,
            f"Sale {order.number} is saved. Take {format_inr(order.total)} in cash.",
        )
        return redirect(reverse("store:pos"))
