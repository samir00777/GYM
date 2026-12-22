"""Demo data: products, a few orders and a gift card."""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.billing.models import Invoice, Payment

from . import services
from .models import Order, Product, ProductCategory

# name, category, price, MRP, GST percent, stock, for the cafe, description
PRODUCTS = [
    (
        "Gainz Whey 1kg, chocolate",
        "Supplements",
        2499,
        2999,
        18,
        80,
        False,
        "Whey protein with cocoa. One scoop of 30 g in 200 ml of water or milk.\n\n"
        "Contains milk. Protein powder is food, it does not replace a meal or medicine.",
    ),
    (
        "Micronised creatine 300g",
        "Supplements",
        999,
        1299,
        18,
        120,
        False,
        "Creatine monohydrate without flavour, ground fine so that it dissolves well.\n\n"
        "Ask your doctor first if you have a kidney problem, are pregnant or under 18.",
    ),
    (
        "Steel shaker 700ml",
        "Accessories",
        499,
        699,
        18,
        200,
        False,
        "Stainless steel, with a mixing grid and a lid that closes tight.",
    ),
    (
        "Volt training tee",
        "Apparel",
        799,
        1199,
        5,
        150,
        False,
        "Light, quick-drying fabric. Unisex fit. Ask at your branch to try your size.",
    ),
    (
        "Leather lifting belt",
        "Accessories",
        1999,
        2599,
        18,
        40,
        False,
        "10 cm wide and 10 mm thick, with a steel buckle. For heavy squats and "
        "deadlifts.",
    ),
    (
        "Cotton lifting straps",
        "Accessories",
        349,
        449,
        18,
        4,
        False,
        "One pair, padded at the wrist. For rows and deadlifts when your grip gives in.",
    ),
    (
        "Resistance band set",
        "Accessories",
        899,
        1199,
        18,
        0,
        False,
        "Three bands, light to heavy, in a bag. For warm-ups and pull-up practice.",
    ),
    (
        "Protein shake",
        "Café",
        199,
        249,
        5,
        400,
        True,
        "Whey, milk and banana, made fresh. Contains milk.",
    ),
    (
        "Cold coffee with whey",
        "Café",
        179,
        220,
        5,
        400,
        True,
        "Strong coffee, milk and a scoop of whey over ice. Contains milk and caffeine.",
    ),
]


def _add_products() -> dict[str, Product]:
    products = {}
    for name, group, price, mrp, gst, stock, is_cafe, text in PRODUCTS:
        category, _ = ProductCategory.objects.get_or_create(
            name=group, defaults={"slug": group.lower().replace("é", "e")}
        )
        products[name], _ = Product.objects.get_or_create(
            slug=name.lower().replace(",", "").replace(" ", "-"),
            defaults={
                "name": name,
                "category": category,
                "description": text,
                "price": Decimal(price),
                "mrp": Decimal(mrp),
                "gst_percent": Decimal(gst),
                "stock": stock,
                "is_cafe_item": is_cafe,
            },
        )
    return products


def _pay(payment, moment) -> None:
    from apps.billing.services import fulfil_payment

    payment.mark_paid()
    fulfil_payment(payment)
    Payment.objects.filter(pk=payment.pk).update(created_at=moment, paid_at=moment)
    Invoice.objects.filter(payment=payment).update(created_at=moment)


def _order(member, lines, moment, status, *, method="UPI", **fields) -> Order:
    fields = {"fulfilment": "PICKUP", "branch": member.branch, **fields}
    order = services.place_order(member, lines, **fields)
    _pay(services.start_payment(order, method), moment)
    Order.objects.filter(pk=order.pk).update(created_at=moment, status=status)
    return order


def load(ctx):
    products = _add_products()
    whey, shaker, tee, belt, shake, coffee = (
        products[name]
        for name in (
            "Gainz Whey 1kg, chocolate",
            "Steel shaker 700ml",
            "Volt training tee",
            "Leather lifting belt",
            "Protein shake",
            "Cold coffee with whey",
        )
    )
    first, second, third = ctx.members[:3]
    if first.orders.exists():
        return
    now = timezone.now()
    _order(first, [(whey, 1), (shaker, 1)], now - timedelta(days=34), "COMPLETED")
    _order(
        first,
        [(tee, 2)],
        now - timedelta(days=12),
        "COMPLETED",
        fulfilment="DELIVERY",
        address="Flat 12, 3rd Cross, Indiranagar, Bengaluru",
        pincode="560038",
    )
    _order(first, [(belt, 1)], now - timedelta(days=1), "READY")
    _order(
        second,
        [(coffee, 1)],
        now - timedelta(days=5),
        "COMPLETED",
        method="CASH",
        fulfilment="COUNTER",
    )
    tomorrow = timezone.localdate() + timedelta(days=1)
    _order(
        third,
        [(shake, 2)],
        now - timedelta(hours=1),
        "PAID",
        pickup_time=timezone.make_aware(datetime.combine(tomorrow, time(18, 30))),
    )
    payment = services.buy_gift_card(
        first.user, Decimal(2000), "friend@example.com", "UPI"
    )
    _pay(payment, now - timedelta(days=8))
