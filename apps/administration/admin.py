from django.contrib import admin

from .models import (
    Announcement,
    AuditLog,
    CommissionRule,
    EquipmentAsset,
    MaintenanceTicket,
    ReportExport,
    StaffShift,
)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read only: a log that can be edited proves nothing."""

    list_display = ["created_at", "actor", "action", "model_name", "object_id"]
    list_filter = ["action", "model_name", "created_at"]
    search_fields = [
        "actor__email",
        "actor__first_name",
        "actor__last_name",
        "model_name",
        "object_id",
    ]
    list_select_related = ["actor"]
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ["title", "branch", "audience", "starts_at", "ends_at", "is_active"]
    list_filter = ["audience", "is_active", "branch"]
    search_fields = ["title", "body"]
    list_select_related = ["branch"]


@admin.register(EquipmentAsset)
class EquipmentAssetAdmin(admin.ModelAdmin):
    list_display = ["name", "branch", "serial_no", "status", "next_service_due"]
    list_filter = ["status", "branch"]
    search_fields = ["name", "serial_no"]
    list_select_related = ["branch"]


@admin.register(MaintenanceTicket)
class MaintenanceTicketAdmin(admin.ModelAdmin):
    list_display = ["asset", "status", "reported_by", "created_at", "resolved_at"]
    list_filter = ["status", "asset__branch"]
    search_fields = ["asset__name", "asset__serial_no", "description"]
    list_select_related = ["asset__branch", "reported_by"]
    autocomplete_fields = ["asset", "reported_by"]


@admin.register(StaffShift)
class StaffShiftAdmin(admin.ModelAdmin):
    list_display = ["staff", "branch", "date", "start_time", "end_time"]
    list_filter = ["branch", "date"]
    search_fields = ["staff__email", "staff__first_name", "staff__last_name"]
    list_select_related = ["staff", "branch"]
    autocomplete_fields = ["staff"]
    date_hierarchy = "date"


@admin.register(CommissionRule)
class CommissionRuleAdmin(admin.ModelAdmin):
    list_display = ["trainer", "applies_to", "percent"]
    list_filter = ["applies_to"]
    search_fields = ["trainer__user__first_name", "trainer__user__last_name"]
    list_select_related = ["trainer__user"]
    autocomplete_fields = ["trainer"]


@admin.register(ReportExport)
class ReportExportAdmin(admin.ModelAdmin):
    list_display = ["report_type", "requested_by", "created_at"]
    list_filter = ["report_type", "created_at"]
    search_fields = [
        "report_type",
        "requested_by__email",
        "requested_by__first_name",
        "requested_by__last_name",
    ]
    list_select_related = ["requested_by"]
    autocomplete_fields = ["requested_by"]
