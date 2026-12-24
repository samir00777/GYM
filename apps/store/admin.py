from django.contrib import admin, messages

from .models import Cart, CartItem, GiftCard, Order, OrderItem, Product, ProductCategory


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    list_filter = ["created_at"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "price", "mrp", "stock", "is_active"]
    list_editable = ["price", "stock", "is_active"]
    list_filter = ["is_active", "is_cafe_item", "category"]
    search_fields = ["name", "description"]
    list_select_related = ["category"]
    prepopulated_fields = {"slug": ["name"]}


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    autocomplete_fields = ["product"]


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ["__str__", "user", "updated_at"]
    list_filter = ["updated_at"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]
    list_select_related = ["user"]
    autocomplete_fields = ["user"]
    exclude = ["session_key"]
    inlines = [CartItemInline]


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ["product", "quantity", "cart", "updated_at"]
    list_filter = ["product__category"]
    search_fields = [
        "product__name",
        "cart__user__email",
        "cart__user__first_name",
        "cart__user__last_name",
    ]
    list_select_related = ["product", "cart__user"]
    autocomplete_fields = ["product", "cart"]


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ["product", "quantity", "price"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["number", "member", "status", "fulfilment", "total", "created_at"]
    list_filter = ["status", "fulfilment", "pickup_branch", "created_at"]
    search_fields = [
        "number",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "member__member_code",
    ]
    list_select_related = ["member__user"]
    autocomplete_fields = ["member", "payment", "gift_card"]
    # The status only moves through the shop, which keeps stock and gift cards right.
    readonly_fields = ["number", "status", "total", "gift_card_amount"]
    date_hierarchy = "created_at"
    inlines = [OrderItemInline]
    actions = ["cancel_orders"]

    @admin.action(description="Cancel, and put the items back in stock")
    def cancel_orders(self, request, queryset):
        cancelled = [order for order in queryset if order.cancel()]
        self.message_user(request, f"{len(cancelled)} orders cancelled.")
        paid = [
            order.number
            for order in cancelled
            if order.payment and self.ask_for_refund(order, request.user)
        ]
        if paid:
            self.message_user(
                request,
                f"Already paid. A refund was requested for: {', '.join(paid)}. "
                "Another person must approve it.",
                messages.WARNING,
            )

    def ask_for_refund(self, order, user):
        from apps.billing.refunds import request_missing_refund

        note = f"Order {order.number} was cancelled."
        return request_missing_refund(order.payment, "OTHER", note, user)


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ["order", "product", "quantity", "price"]
    list_filter = ["product__category"]
    search_fields = ["order__number", "product__name"]
    list_select_related = ["order", "product"]
    autocomplete_fields = ["order", "product"]


@admin.register(GiftCard)
class GiftCardAdmin(admin.ModelAdmin):
    list_display = ["__str__", "amount", "balance", "recipient_email", "expires_on"]
    list_filter = ["is_active", "expires_on"]
    search_fields = [
        "code",
        "recipient_email",
        "purchaser__email",
        "purchaser__first_name",
        "purchaser__last_name",
    ]
    list_select_related = ["purchaser"]
    autocomplete_fields = ["purchaser", "payment"]
