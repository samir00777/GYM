from django.contrib import admin

from .models import Notification, NotificationPreference, Reminder


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["title", "user", "category", "is_read", "created_at"]
    list_filter = ["category", "is_read", "created_at"]
    search_fields = ["title", "message", "user__email"]
    list_select_related = ["user"]
    raw_id_fields = ["user"]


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
    raw_id_fields = ["user"]


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ["template_key", "user", "channel", "send_at", "sent"]
    list_filter = ["sent", "channel", "template_key"]
    search_fields = ["user__email", "template_key", "dedupe_key"]
    list_select_related = ["user"]
    raw_id_fields = ["user"]
    date_hierarchy = "send_at"
