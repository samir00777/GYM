from django.contrib import admin

from .models import Delivery, Notification, NotificationPreference, Reminder


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["title", "user", "category", "is_read", "created_at"]
    list_filter = ["category", "is_read", "created_at"]
    search_fields = [
        "title",
        "message",
        "user__email",
        "user__first_name",
        "user__last_name",
    ]
    list_select_related = ["user"]
    autocomplete_fields = ["user"]


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = [
        "user",
        "email_on",
        "sms_on",
        "whatsapp_on",
        "quiet_start",
        "quiet_end",
    ]
    list_filter = ["email_on", "sms_on", "whatsapp_on"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]
    list_select_related = ["user"]
    autocomplete_fields = ["user"]


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ["template_key", "user", "channel", "send_at", "sent"]
    list_filter = ["sent", "channel", "template_key"]
    search_fields = [
        "user__email",
        "user__first_name",
        "user__last_name",
        "template_key",
        "dedupe_key",
    ]
    list_select_related = ["user"]
    autocomplete_fields = ["user"]
    date_hierarchy = "send_at"


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ["subject", "address", "channel", "status", "attempts", "created_at"]
    list_filter = ["status", "channel", "template_key"]
    search_fields = [
        "address",
        "subject",
        "user__email",
        "user__first_name",
        "user__last_name",
    ]
    autocomplete_fields = ["user"]
    exclude = ["body", "html", "attachments"]  # They can hold login links and codes.
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
