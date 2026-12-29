"""Dummy Razorpay: admin. Read only, as the list of payments at a real provider."""

from django.contrib import admin

from .models import DemoOrder, DemoPayment, DemoRefund


class ReadOnlyAdmin(admin.ModelAdmin):
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(DemoOrder)
class DemoOrderAdmin(ReadOnlyAdmin):
    list_display = ("order_id", "in_rupees", "status", "receipt", "created_at")
    list_filter = ("status",)
    search_fields = ("order_id", "receipt")

    @admin.display(description="Amount", ordering="amount")
    def in_rupees(self, order):
        return f"₹{order.rupees:,.2f}"


@admin.register(DemoPayment)
class DemoPaymentAdmin(ReadOnlyAdmin):
    list_display = (
        "payment_id",
        "order",
        "method",
        "detail",
        "status",
        "error",
        "created_at",
    )
    list_filter = ("status", "method")
    search_fields = ("payment_id", "order__order_id", "detail")
    list_select_related = ("order",)


@admin.register(DemoRefund)
class DemoRefundAdmin(ReadOnlyAdmin):
    list_display = ("refund_id", "payment", "in_rupees", "receipt", "created_at")
    search_fields = ("refund_id", "payment__payment_id", "receipt")
    list_select_related = ("payment",)

    @admin.display(description="Amount", ordering="amount")
    def in_rupees(self, refund):
        return f"₹{refund.amount / 100:,.2f}"
