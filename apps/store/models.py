import secrets
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models, transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.core.tax import STATES


def new_order_number():
    return "GFO-" + secrets.token_hex(4).upper()


def new_gift_code():
    return "GIFT-" + secrets.token_hex(6).upper()


class ProductCategory(TimeStampedModel):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "product categories"

    def __str__(self):
        return self.name


class Product(TimeStampedModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    category = models.ForeignKey(
        ProductCategory, on_delete=models.PROTECT, related_name="products"
    )
    description = models.TextField(blank=True)
    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="GST included",
    )
    mrp = models.DecimalField("MRP", max_digits=8, decimal_places=2)
    gst_percent = models.DecimalField(
        "GST percent", max_digits=4, decimal_places=2, default=Decimal("18")
    )
    sac_or_hsn = models.CharField(
        "SAC or HSN code",
        max_length=8,
        blank=True,
        validators=[RegexValidator(r"^\d{4,8}$", "Use 4 to 8 digits.")],
        help_text="Stands on the invoice. Your accountant knows it.",
    )
    stock = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="products/", blank=True)
    is_cafe_item = models.BooleanField("café item", default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("store:product_detail", args=[self.slug])

    def discount_percent(self):
        if not self.mrp or self.price >= self.mrp:
            return 0
        return round((self.mrp - self.price) * 100 / self.mrp)

    def in_stock(self):
        return self.is_active and self.stock > 0


class Cart(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="cart",
    )
    session_key = models.CharField(max_length=40, blank=True, db_index=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Cart of {self.user or 'a visitor'}"

    def total(self):
        return sum(
            (item.subtotal() for item in self.items.select_related("product")),
            Decimal(0),
        )

    def item_count(self):
        return self.items.aggregate(count=models.Sum("quantity"))["count"] or 0


class CartItem(TimeStampedModel):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")
    quantity = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product"], name="one_cart_line_per_product"
            )
        ]

    def __str__(self):
        return f"{self.product} x {self.quantity}"

    def subtotal(self):
        return self.product.price * self.quantity


class Order(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for payment"
        PAID = "PAID", "Paid"
        READY = "READY", "Ready"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class Fulfilment(models.TextChoices):
        PICKUP = "PICKUP", "Pick up at a branch"
        DELIVERY = "DELIVERY", "Delivery"
        COUNTER = "COUNTER", "Bought at the counter"

    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    number = models.CharField(
        max_length=20, unique=True, default=new_order_number, editable=False
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    fulfilment = models.CharField(
        max_length=10, choices=Fulfilment.choices, default=Fulfilment.PICKUP
    )
    pickup_branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    pickup_time = models.DateTimeField(null=True, blank=True)
    address = models.TextField(max_length=400, blank=True)
    pincode = models.CharField(max_length=6, blank=True)
    state = models.CharField(
        max_length=2,
        choices=STATES,
        blank=True,
        help_text="Goods sent to another state need IGST",
    )
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    gift_card = models.ForeignKey(
        "store.GiftCard",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    gift_card_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Part of the total taken from the gift card",
    )
    payment = models.OneToOneField(
        "billing.Payment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="store_order",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number

    def mark_paid(self):
        if self.status == self.Status.PENDING:
            self.status = self.Status.PAID
            self.save(update_fields=["status", "updated_at"])

    def payable(self):
        """What is left to pay after the gift card."""
        return self.total - self.gift_card_amount

    @transaction.atomic
    def cancel(self):
        """Cancel, and give back the stock and what the gift card paid.

        False once the order is finished.
        """
        updated = Order.objects.filter(
            pk=self.pk, status__in=[self.Status.PENDING, self.Status.PAID]
        ).update(status=self.Status.CANCELLED, updated_at=timezone.now())
        if not updated:
            return False
        for item in self.items.all():
            Product.objects.filter(pk=item.product_id).update(
                stock=F("stock") + item.quantity
            )
        self.refresh_from_db()
        if self.gift_card_id and self.gift_card_amount:
            GiftCard.objects.filter(pk=self.gift_card_id).update(
                balance=F("balance") + self.gift_card_amount
            )
            self.gift_card_amount = Decimal(0)
            self.save(update_fields=["gift_card_amount", "updated_at"])
        return True


class OrderItem(TimeStampedModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="order_items"
    )
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(
        max_digits=8, decimal_places=2, help_text="Each, when ordered"
    )
    gst_percent = models.DecimalField(
        "GST percent",
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="When ordered",
    )

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.product} x {self.quantity}"

    def line_total(self):
        return self.price * self.quantity

    def gst_rate(self):
        """The rate of the day of the order. Old orders did not save it."""
        if self.gst_percent is None:
            return self.product.gst_percent
        return self.gst_percent


class GiftCard(TimeStampedModel):
    code = models.CharField(
        max_length=20, unique=True, default=new_gift_code, editable=False
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    balance = models.DecimalField(max_digits=8, decimal_places=2)
    purchaser = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="gift_cards",
    )
    recipient_email = models.EmailField()
    expires_on = models.DateField()
    is_active = models.BooleanField(
        default=False, help_text="Turned on when it is paid for"
    )
    payment = models.OneToOneField(
        "billing.Payment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="gift_card",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.code[:9]}… ₹{self.balance}"

    def redeem(self, amount):
        """Take up to amount from the balance. Returns what was taken."""
        if not self.is_active or self.expires_on < timezone.localdate():
            return Decimal(0)
        taken = min(self.balance, Decimal(amount))
        updated = GiftCard.objects.filter(pk=self.pk, balance__gte=taken).update(
            balance=F("balance") - taken
        )
        self.refresh_from_db()
        return taken if updated else Decimal(0)
