from django.contrib import admin

from . import services
from .models import (
    ClassPack,
    Coupon,
    CreditNote,
    CreditWallet,
    Invoice,
    MembershipPlan,
    MembershipTransfer,
    Payment,
    Referral,
    Refund,
    Subscription,
    TaxChange,
    WebhookEvent,
)

MEMBER_SEARCH = (
    "member__member_code",
    "member__user__email",
    "member__user__first_name",
    "member__user__last_name",
)


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "tier",
        "plan_type",
        "duration_months",
        "price",
        "price_with_gst",
        "access_scope",
        "is_popular",
        "is_active",
    )
    list_filter = ("is_active", "tier", "plan_type", "duration_months")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("member", "plan", "branch", "start_date", "end_date", "status")
    list_filter = ("status", "branch", "plan")
    search_fields = MEMBER_SEARCH
    list_select_related = ("member__user", "plan", "branch")
    autocomplete_fields = ("member", "payer", "payment")
    date_hierarchy = "end_date"


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "discount_type",
        "value",
        "valid_from",
        "valid_to",
        "used_count",
        "max_uses",
    )
    list_filter = ("discount_type", "valid_to")
    search_fields = ("code",)
    filter_horizontal = ("plans",)
    readonly_fields = ("used_count",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "member",
        "purpose",
        "amount",
        "method",
        "status",
        "branch",
        "paid_at",
    )
    list_filter = ("status", "purpose", "method", "gateway", "branch")
    search_fields = (*MEMBER_SEARCH, "gateway_order_id", "gateway_payment_id")
    list_select_related = ("member__user", "branch")
    autocomplete_fields = ("member", "coupon", "class_pack")
    # A new state here would move no money. Refunds are made in /billing/refunds/.
    readonly_fields = ("status", "refunded_amount", "fulfilled_at")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        """A sale is made at the counter or in the checkout, so it gets its invoice."""
        return False


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_type", "gateway", "received_at", "processed_at", "error")
    list_filter = ("gateway", "event_type", "processed_at")
    search_fields = ("event_id", "error")
    date_hierarchy = "received_at"
    exclude = ("payload",)  # Bank details of members.

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "payment", "taxable_amount", "gst_amount", "created_at")
    list_filter = ("created_at", "payment__purpose")
    search_fields = (
        "number",
        "payment__member__user__email",
        "payment__member__user__first_name",
        "payment__member__user__last_name",
    )
    list_select_related = ("payment",)
    autocomplete_fields = ("payment",)
    readonly_fields = ("number", "pdf")


@admin.register(ClassPack)
class ClassPackAdmin(admin.ModelAdmin):
    list_display = ("name", "credits", "price", "validity_days", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(CreditWallet)
class CreditWalletAdmin(admin.ModelAdmin):
    list_display = ("member", "balance", "expires_on")
    list_filter = ("expires_on",)
    search_fields = MEMBER_SEARCH
    list_select_related = ("member__user",)
    autocomplete_fields = ("member",)


@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    list_display = ("referrer", "referred", "reward_given", "created_at")
    list_filter = ("reward_given",)
    search_fields = (
        "referrer__user__email",
        "referrer__user__first_name",
        "referrer__user__last_name",
        "referred__user__email",
        "referred__user__first_name",
        "referred__user__last_name",
    )
    list_select_related = ("referrer__user", "referred__user")
    autocomplete_fields = ("referrer", "referred")


@admin.register(MembershipTransfer)
class MembershipTransferAdmin(admin.ModelAdmin):
    list_display = ("subscription", "to_email", "fee", "status", "created_at")
    list_filter = ("status",)
    search_fields = (
        "to_email",
        "subscription__member__user__email",
        "subscription__member__user__first_name",
        "subscription__member__user__last_name",
    )
    list_select_related = ("subscription__member__user", "subscription__plan")
    autocomplete_fields = ("subscription", "payment")


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    """Only to look at. Refunds are decided in /billing/refunds/, with all rules."""

    list_display = ("id", "payment", "amount", "reason", "method", "status", "done_at")
    list_filter = ("status", "reason", "method")
    search_fields = (
        "payment__member__user__email",
        "payment__member__user__first_name",
        "payment__member__user__last_name",
        "gateway_refund_id",
    )
    list_select_related = ("payment",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(CreditNote)
class CreditNoteAdmin(admin.ModelAdmin):
    list_display = ("number", "invoice", "taxable_amount", "gst_amount", "created_at")
    search_fields = ("number", "invoice__number")
    list_select_related = ("invoice",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TaxChange)
class TaxChangeAdmin(admin.ModelAdmin):
    """New GST rate for many items at once. It starts by itself on its day."""

    list_display = ("scope", "category", "rate", "valid_from", "applied_at")
    list_filter = ("scope",)
    fields = ("scope", "category", "rate", "valid_from")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # What has started is part of the history. A planned one can be taken back.
        if obj and obj.applied_at:
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        obj.created_by = request.user
        super().save_model(request, obj, form, change)
        services.apply_due_tax_changes()
