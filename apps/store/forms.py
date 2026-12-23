import re
from datetime import timedelta
from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.core import ratelimit
from apps.core.models import Branch
from apps.core.tax import STATES
from apps.core.utils import format_inr
from apps.members.models import MemberProfile

from .models import Order, Product, ProductCategory
from .services import MAX_QUANTITY, cafe_branches, find_gift_card, is_open_at

ONLINE_METHODS = [("UPI", "UPI"), ("CARD", "Card"), ("NET_BANKING", "Net banking")]
ADDRESS_HELP = "Enter the full address with house number, street and city."
PINCODE_HELP = "Enter a 6-digit PIN code that does not start with 0."
MIN_GIFT, MAX_GIFT = Decimal(500), Decimal(25000)
CAFE_NOTICE = timedelta(minutes=15)
CAFE_AHEAD = timedelta(days=2)
SORTS = {
    "name": ("Name", ["name"]),
    "price": ("Lowest price", ["price", "name"]),
    "-price": ("Highest price", ["-price", "name"]),
    "new": ("Newest", ["-created_at", "name"]),
}


class ItemsWidget(forms.Widget):
    """A number box per product. The value is a dict of product id to quantity."""

    template_name = "store/items_widget.html"
    use_fieldset = True
    products = ()

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        value = value or {}
        context["rows"] = [
            {
                "product": product,
                "input": f"{name}-{product.pk}",
                "quantity": value.get(product.pk, 0),
                "max": min(product.stock, MAX_QUANTITY),
            }
            for product in self.products
        ]
        return context

    def value_from_datadict(self, data, files, name):
        return {
            product.pk: data.get(f"{name}-{product.pk}", "")
            for product in self.products
        }

    def value_omitted_from_data(self, data, files, name):
        return not any(key.startswith(f"{name}-") for key in data)

    def id_for_label(self, id_):
        return ""


class ItemsField(forms.Field):
    """Cleans to a list of (product, quantity) with at least one entry."""

    widget = ItemsWidget
    default_error_messages = {"required": "Choose at least one product."}

    def set_products(self, products) -> None:
        self.products = self.widget.products = list(products)

    def clean(self, value):
        lines = []
        for product in self.products:
            text = str((value or {}).get(product.pk) or "0").strip()
            if not text.isdecimal():
                raise forms.ValidationError(f"Enter a whole number for {product.name}.")
            quantity = int(text)
            if quantity > min(product.stock, MAX_QUANTITY):
                raise forms.ValidationError(
                    f"Only {min(product.stock, MAX_QUANTITY)} of {product.name} "
                    "can be ordered now."
                )
            if quantity:
                lines.append((product, quantity))
        if not lines:
            raise forms.ValidationError(self.error_messages["required"])
        return lines


class ProductFilterForm(forms.Form):
    q = forms.CharField(
        label="Search",
        required=False,
        max_length=80,
        widget=forms.TextInput(attrs={"type": "search"}),
    )
    category = forms.ModelChoiceField(
        ProductCategory.objects.filter(
            products__is_active=True, products__is_cafe_item=False
        ).distinct(),
        to_field_name="slug",
        required=False,
        empty_label="All products",
    )
    sort = forms.ChoiceField(
        label="Sort by",
        choices=[(key, label) for key, (label, _) in SORTS.items()],
        required=False,
    )
    in_stock = forms.BooleanField(label="In stock only", required=False)


class AddToCartForm(forms.Form):
    product = forms.ModelChoiceField(
        Product.objects.filter(is_active=True, is_cafe_item=False),
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": "This product is no longer for sale."},
    )
    quantity = forms.IntegerField(
        min_value=1,
        initial=1,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
    )

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        product = self.cleaned_data.get("product")
        if quantity > MAX_QUANTITY:
            raise forms.ValidationError(
                f"You can order {MAX_QUANTITY} of one product at most."
            )
        if product and not product.in_stock():
            raise forms.ValidationError(f"{product.name} is sold out.")
        if product and quantity > product.stock:
            raise forms.ValidationError(f"Only {product.stock} left.")
        return quantity


def online_method_field() -> forms.ChoiceField:
    return forms.ChoiceField(
        label="Pay with",
        choices=ONLINE_METHODS,
        initial="UPI",
        widget=forms.RadioSelect,
    )


class StoreCheckoutForm(forms.Form):
    fulfilment = forms.ChoiceField(
        label="How do you want it",
        choices=[
            (Order.Fulfilment.PICKUP, "Pick up at a branch"),
            (Order.Fulfilment.DELIVERY, "Deliver to my address"),
        ],
        initial=Order.Fulfilment.PICKUP,
        widget=forms.RadioSelect,
    )
    branch = forms.ModelChoiceField(
        Branch.objects.all(),
        label="Pick-up branch",
        empty_label="Choose a branch",
        error_messages={"required": "Choose where you want to pick it up."},
    )
    address = forms.CharField(
        label="Delivery address",
        max_length=400,
        error_messages={"required": ADDRESS_HELP},
        widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}),
    )
    pincode = forms.CharField(
        label="PIN code",
        max_length=6,
        error_messages={"required": PINCODE_HELP},
        widget=forms.TextInput(
            attrs={"inputmode": "numeric", "autocomplete": "postal-code"}
        ),
    )
    state = forms.ChoiceField(
        choices=[("", "Choose the state"), *STATES],
        error_messages={"required": "Choose the state of the address."},
    )
    gift_code = forms.CharField(
        label="Gift card code",
        max_length=30,
        required=False,
        help_text="It pays as much as its balance allows. You pay the rest.",
    )
    method = online_method_field()

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if self.is_bound:
            self._require_for(self.data.get(self.add_prefix("fulfilment")))

    def _require_for(self, fulfilment) -> None:
        """Only the fields of the chosen way to receive the order are needed."""
        delivery = fulfilment == Order.Fulfilment.DELIVERY
        self.fields["branch"].required = not delivery
        self.fields["address"].required = delivery
        self.fields["pincode"].required = delivery
        self.fields["state"].required = delivery

    def _is_delivery(self) -> bool:
        return self.cleaned_data.get("fulfilment") == Order.Fulfilment.DELIVERY

    def clean_branch(self):
        return None if self._is_delivery() else self.cleaned_data["branch"]

    def clean_address(self):
        if not self._is_delivery():
            return ""
        address = self.cleaned_data["address"]
        if len(address) < 10:
            raise forms.ValidationError(ADDRESS_HELP)
        return address

    def clean_pincode(self):
        if not self._is_delivery():
            return ""
        pincode = self.cleaned_data["pincode"]
        if not re.fullmatch(r"[1-9][0-9]{5}", pincode):
            raise forms.ValidationError(PINCODE_HELP)
        return pincode

    def clean_state(self):
        return self.cleaned_data["state"] if self._is_delivery() else ""

    def clean(self):
        # The page shows the fields of the other choice when the member switches, and
        # none of them may be labelled as optional then.
        for name in ("branch", "address", "pincode", "state"):
            self.fields[name].required = True
        return super().clean()

    def clean_gift_code(self):
        """Cleans to the GiftCard, or None when the box is empty."""
        code = self.cleaned_data["gift_code"]
        if not code:
            return None
        if ratelimit.is_blocked("gift-card", self.user.pk):
            raise forms.ValidationError("Too many wrong codes. Try again in an hour.")
        card = find_gift_card(code)
        if card is None:
            ratelimit.hit("gift-card", self.user.pk, 10, 3600)
            raise forms.ValidationError(
                "This code is not valid, has expired or has no balance left."
            )
        return card


class CafeOrderForm(forms.Form):
    branch = forms.ModelChoiceField(
        Branch.objects.none(), label="Collect at", empty_label="Choose a branch"
    )
    items = ItemsField(label="What would you like")
    pickup_time = forms.DateTimeField(
        label="Pick-up time",
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
        ),
        help_text="At least 15 minutes from now, up to 2 days ahead.",
    )
    method = online_method_field()

    def __init__(self, *args, products, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = cafe_branches()
        self.fields["items"].set_products(products)

    def clean_pickup_time(self):
        moment, now = self.cleaned_data["pickup_time"], timezone.now()
        # The input has no seconds, so "15 minutes from now" may lose up to one minute.
        if moment < now + CAFE_NOTICE - timedelta(minutes=1):
            raise forms.ValidationError(
                "We need 15 minutes to prepare your order. Choose a later time."
            )
        if moment > now + CAFE_AHEAD:
            raise forms.ValidationError("Choose a time within the next 2 days.")
        branch = self.cleaned_data.get("branch")
        if branch and not is_open_at(branch, moment):
            raise forms.ValidationError(
                f"{branch} is closed then. Choose a time during its opening hours."
            )
        return moment


class GiftCardForm(forms.Form):
    amount = forms.DecimalField(
        label="Amount in rupees",
        max_digits=8,
        decimal_places=0,
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "step": "100"}),
        help_text=f"{format_inr(MIN_GIFT)} to {format_inr(MAX_GIFT)}, "
        "in steps of ₹100.",
    )
    recipient_email = forms.EmailField(
        label="Email of the person you give it to",
        help_text="We mail the code to this address when the card is paid.",
    )
    method = online_method_field()

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not MIN_GIFT <= amount <= MAX_GIFT:
            raise forms.ValidationError(
                f"Choose an amount from {format_inr(MIN_GIFT)} to "
                f"{format_inr(MAX_GIFT)}."
            )
        if amount % 100:
            raise forms.ValidationError("Choose a multiple of ₹100.")
        return amount


class POSSaleForm(forms.Form):
    branch = forms.ModelChoiceField(Branch.objects.all(), empty_label="Choose a branch")
    member_code = forms.CharField(
        max_length=12,
        required=False,
        help_text="For example GF-000123. Leave empty for a visitor.",
    )
    items = ItemsField(label="Products")
    method = forms.ChoiceField(
        label="Payment",
        choices=[("CASH", "Cash"), ("UPI", "UPI"), ("CARD", "Card")],
        initial="CASH",
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, products, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["items"].set_products(products)
        if user.role != "ADMIN":
            del self.fields["branch"]

    def clean(self):
        """Adds "member" and "branch" to the cleaned data."""
        data = super().clean()
        code = (data.get("member_code") or "").strip()
        data["member"] = None
        if code:
            data["member"] = (
                MemberProfile.objects.select_related("user")
                .filter(member_code__iexact=code, user__is_active=True)
                .first()
            )
            if data["member"] is None:
                self.add_error("member_code", "No member has this code.")
        if self.user.role != "ADMIN":
            data["branch"] = self.user.home_branch
            if data["branch"] is None:
                raise forms.ValidationError(
                    "Your account has no branch yet. Ask an admin to set one."
                )
        return data
