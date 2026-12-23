import re
from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import Payment

from .models import Cart, CartItem, GiftCard, Order, OrderItem, Product

MAX_QUANTITY = 20
UNPAID_MINUTES = 30
GIFT_CARD_DAYS = 365
CART_SESSION_KEY = "cart_id"

Line = tuple[Product, int]


# Cart


def find_cart(request) -> Cart | None:
    """The cart of this member or visitor, without making one."""
    if request.user.is_authenticated:
        return Cart.objects.filter(user=request.user).first()
    key = request.session.session_key
    if not key or CART_SESSION_KEY not in request.session:
        return None
    return Cart.objects.filter(user=None, session_key=key).first()


def get_or_create_cart(request) -> Cart:
    """One cart per member; visitors get one tied to their session."""
    if request.user.is_authenticated:
        return Cart.objects.get_or_create(user=request.user)[0]
    cart = find_cart(request)
    if cart is None:
        if not request.session.session_key:
            request.session.create()
        cart = Cart.objects.create(session_key=request.session.session_key)
        # The session key changes at login, so the merge finds the cart by this id.
        request.session[CART_SESSION_KEY] = cart.pk
    return cart


def cart_count(request) -> int:
    """Items in the cart, for the badge in the navbar."""
    cart = find_cart(request)
    return cart.item_count() if cart else 0


def _limit(product: Product) -> int:
    return min(product.stock, MAX_QUANTITY)


def _check_quantity(product: Product, quantity: int) -> None:
    if not product.in_stock():
        raise ValidationError(f"{product.name} is sold out.")
    if quantity > product.stock:
        raise ValidationError(f"Only {product.stock} of {product.name} left.")
    if quantity > MAX_QUANTITY:
        raise ValidationError(f"You can order {MAX_QUANTITY} of one product at most.")


@transaction.atomic
def add_to_cart(cart: Cart, product: Product, quantity: int = 1) -> CartItem:
    """Add to what is already in the cart; the stock is checked for both together."""
    item = cart.items.filter(product=product).first()
    wanted = quantity + (item.quantity if item else 0)
    _check_quantity(product, wanted)
    if item is None:
        return cart.items.create(product=product, quantity=wanted)
    item.quantity = wanted
    item.save(update_fields=["quantity", "updated_at"])
    return item


def set_quantity(item: CartItem, quantity: int) -> None:
    """Change one line of the cart; 0 removes it."""
    if quantity < 1:
        item.delete()
        return
    _check_quantity(item.product, quantity)
    item.quantity = quantity
    item.save(update_fields=["quantity", "updated_at"])


@transaction.atomic
def merge_carts(session, user) -> None:
    """Move what a visitor put in the cart to their own cart when they log in."""
    cart_id = session.pop(CART_SESSION_KEY, None)
    visitor = Cart.objects.filter(pk=cart_id, user=None).first() if cart_id else None
    if visitor is None or user.role != "MEMBER":
        return
    own, _ = Cart.objects.get_or_create(user=user)
    lines = {item.product_id: item for item in own.items.all()}
    for item in visitor.items.select_related("product"):
        mine = lines.get(item.product_id)
        total = item.quantity + (mine.quantity if mine else 0)
        quantity = min(total, _limit(item.product))
        if quantity < 1:
            continue
        CartItem.objects.update_or_create(
            cart=own, product=item.product, defaults={"quantity": quantity}
        )
    visitor.delete()


# Orders


def reduce_stock(product: Product, quantity: int) -> None:
    """Take items out of stock in one step, so two buyers never get the last one."""
    taken = Product.objects.filter(
        pk=product.pk, is_active=True, stock__gte=quantity
    ).update(stock=F("stock") - quantity)
    if taken:
        return
    product.refresh_from_db(fields=["stock", "is_active"])
    if product.in_stock():
        raise ValidationError(f"Only {product.stock} of {product.name} left.")
    raise ValidationError(f"{product.name} is sold out.")


def release_unpaid_orders() -> int:
    """Cancel orders that waited half an hour for a payment. Their stock is free again."""
    limit = timezone.now() - timedelta(minutes=UNPAID_MINUTES)
    waiting = Order.objects.filter(status="PENDING", created_at__lt=limit).exclude(
        payment__status__in=Payment.MONEY_IN
    )
    return sum(order.cancel() for order in waiting)


def place_order(
    member,
    lines: Iterable[Line],
    *,
    fulfilment: str,
    branch=None,
    pickup_time: datetime | None = None,
    address: str = "",
    pincode: str = "",
    state: str = "",
    gift_card: GiftCard | None = None,
) -> Order:
    """Reserve the stock and save an order that waits for its payment.

    A gift card pays as much as it can right away; cancelling gives it back. Raises a
    ValidationError, and changes nothing, when an item or the card falls short.
    """
    lines = [(product, quantity) for product, quantity in lines if quantity > 0]
    if not lines:
        raise ValidationError("Choose at least one product.")
    release_unpaid_orders()
    with transaction.atomic():
        order = Order.objects.create(
            member=member,
            fulfilment=fulfilment,
            pickup_branch=branch,
            pickup_time=pickup_time,
            address=address,
            pincode=pincode,
            state=state,
        )
        items = []
        for product, quantity in lines:
            reduce_stock(product, quantity)
            product.refresh_from_db(fields=["price", "gst_percent"])
            items.append(
                OrderItem(
                    order=order,
                    product=product,
                    quantity=quantity,
                    price=product.price,
                    gst_percent=product.gst_percent,
                )
            )
        OrderItem.objects.bulk_create(items)
        order.total = sum((item.line_total() for item in items), Decimal(0))
        if gift_card:
            taken = gift_card.redeem(order.total)
            if not taken:
                raise ValidationError("This gift card has no balance left.")
            order.gift_card, order.gift_card_amount = gift_card, taken
        order.save()
    return order


def included_gst(order: Order) -> Decimal:
    """GST inside the part of the order that is still to pay."""
    if not order.total:
        return Decimal(0)
    gst = sum(
        (
            item.line_total() * item.gst_rate() / (100 + item.gst_rate())
            for item in order.items.select_related("product")
        ),
        Decimal(0),
    )
    share = gst * order.payable() / order.total
    return share.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def start_payment(order: Order, method: str = "UPI"):
    """Open the payment for what the gift card did not cover."""
    from apps.billing.services import create_payment_order

    order.payment = create_payment_order(
        order.member,
        "STORE",
        order.payable(),
        gst_amount=included_gst(order),
        method=method,
        branch=order.pickup_branch,
    )
    order.save(update_fields=["payment", "updated_at"])
    return order.payment


@transaction.atomic
def complete_order(order: Order) -> Order:
    """Called once an order is paid. A second call changes nothing.

    A payment that arrives after the order was released takes the stock again; if that
    is no longer possible the member and the branch are told to settle a refund.
    """
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status == Order.Status.CANCELLED and not _revive(order):
        _tell_about_refund(order)
        return order
    if order.status != Order.Status.PENDING:
        return order
    order.mark_paid()
    if order.fulfilment == Order.Fulfilment.COUNTER:
        order.status = Order.Status.COMPLETED
        order.save(update_fields=["status", "updated_at"])
    else:
        _tell_staff(order, f"New order {order.number}", _what_to_do(order))
    return order


def _revive(order: Order) -> bool:
    paid = order.payment.amount if order.payment else Decimal(0)
    missing = order.total - paid
    try:
        with transaction.atomic():
            for item in order.items.select_related("product"):
                reduce_stock(item.product, item.quantity)
            if missing > 0:
                card = order.gift_card
                if card is None or card.redeem(missing) != missing:
                    raise ValidationError("The gift card has been used elsewhere.")
                order.gift_card_amount = missing
            order.status = Order.Status.PENDING
            order.save(update_fields=["status", "gift_card_amount", "updated_at"])
    except ValidationError:
        order.refresh_from_db()
        return False
    return True


def return_order(order: Order) -> bool:
    """The goods are back: into the stock, and the gift card gets its part again."""
    with transaction.atomic():
        Order.objects.filter(pk=order.pk, status__in=["READY", "COMPLETED"]).update(
            status="PAID"
        )
        return order.cancel()


def _what_to_do(order: Order) -> str:
    items = ", ".join(
        f"{item.quantity} x {item.product.name}"
        for item in order.items.select_related("product")
    )
    if order.fulfilment == Order.Fulfilment.DELIVERY:
        return f"To deliver: {items}."
    if order.pickup_time:
        when = timezone.localtime(order.pickup_time)
        return f"For pick-up on {when:%d %b at %H:%M}: {items}."
    return f"For pick-up: {items}."


def _tell_staff(order: Order, title: str, message: str) -> None:
    from django.contrib.auth import get_user_model

    from apps.notifications.services import notify

    if not order.pickup_branch_id:
        people = Q(role="ADMIN")
    else:
        people = Q(role__in=["FRONT_DESK", "BRANCH_MANAGER"]) & Q(
            home_branch=order.pickup_branch_id
        )
    for user in get_user_model().objects.filter(people, is_active=True):
        notify(user, title, message, reverse("store:orders"), "STORE")


def _tell_about_refund(order: Order) -> None:
    from apps.billing.refunds import request_missing_refund
    from apps.core.utils import format_inr
    from apps.notifications.services import notify

    amount = format_inr(order.payment.amount) if order.payment else ""
    if order.member:
        notify(
            order.member.user,
            f"Order {order.number} could not be filled",
            f"Your payment came after {UNPAID_MINUTES} minutes and an item has sold "
            f"out. The gym refunds {amount}.",
            reverse("store:orders"),
            "STORE",
        )
    if order.payment:
        request_missing_refund(
            order.payment,
            "OTHER",
            f"Order {order.number} was paid too late and an item has sold out.",
        )


def orders_for(user) -> QuerySet:
    """A member's own orders, a branch's orders for its staff, all for an admin."""
    orders = Order.objects.select_related(
        "member__user", "pickup_branch", "payment"
    ).prefetch_related("items__product")
    if user.role == "MEMBER":
        return orders.filter(member=user.member_profile)
    if user.role == "ADMIN":
        return orders
    if not user.is_staff_role() or user.home_branch_id is None:
        return orders.none()
    return orders.filter(pickup_branch=user.home_branch_id)


def mark_ready(order: Order) -> bool:
    """A paid order is packed. The member is told where to get it."""
    from apps.notifications.services import notify

    updated = Order.objects.filter(pk=order.pk, status="PAID").update(
        status="READY", updated_at=timezone.now()
    )
    if updated and order.member:
        delivery = order.fulfilment == Order.Fulfilment.DELIVERY
        notify(
            order.member.user,
            f"Order {order.number} is {'on its way' if delivery else 'ready'}",
            "" if delivery else f"Pick it up at {order.pickup_branch}.",
            reverse("store:orders"),
            "STORE",
        )
    return bool(updated)


def mark_completed(order: Order) -> bool:
    """The member has the goods."""
    return bool(
        Order.objects.filter(pk=order.pk, status__in=["PAID", "READY"]).update(
            status="COMPLETED", updated_at=timezone.now()
        )
    )


# Cafe


def cafe_branches() -> QuerySet:
    """Branches that list a cafe among their amenities; all if none does."""
    from apps.core.models import Branch

    found = Branch.objects.filter(amenities__name__istartswith="caf").distinct()
    return found if found.exists() else Branch.objects.all()


def is_open_at(branch, moment: datetime) -> bool:
    if branch.is_24x7:
        return True
    local = timezone.localtime(moment)
    hours = branch.opening_hours.get(str(local.weekday()))
    return bool(hours) and hours[0] <= local.strftime("%H:%M") < hours[1]


# Gift cards


def find_gift_card(code: str) -> GiftCard | None:
    """A card that can pay now. Spaces and small letters in the code do not matter."""
    code = re.sub(r"\s+", "", code or "").upper()
    return GiftCard.objects.filter(
        code=code,
        is_active=True,
        balance__gt=0,
        expires_on__gte=timezone.localdate(),
    ).first()


def buy_gift_card(user, amount: Decimal, recipient_email: str, method: str = "UPI"):
    """Save a card that is still switched off, and open its payment."""
    from apps.billing.services import create_payment_order

    with transaction.atomic():
        payment = create_payment_order(
            user.member_profile, "GIFT_CARD", amount, method=method
        )
        GiftCard.objects.create(
            amount=amount,
            balance=amount,
            purchaser=user,
            recipient_email=recipient_email,
            expires_on=timezone.localdate() + timedelta(days=GIFT_CARD_DAYS),
            payment=payment,
        )
    return payment


@transaction.atomic
def activate_gift_card(card: GiftCard) -> None:
    """Switch a paid card on, once, and mail its code to the person it is for."""
    expires_on = timezone.localdate() + timedelta(days=GIFT_CARD_DAYS)
    if not GiftCard.objects.filter(pk=card.pk, is_active=False).update(
        is_active=True, expires_on=expires_on
    ):
        return
    card.refresh_from_db()
    transaction.on_commit(lambda: _mail_gift_card(card), robust=True)


def _mail_gift_card(card: GiftCard) -> None:
    from apps.core.utils import send_templated_email

    giver = card.purchaser.get_full_name() if card.purchaser else ""
    send_templated_email(
        "You have a gift card",
        "gift_card",
        {"card": card, "giver": giver},
        card.recipient_email,
    )
