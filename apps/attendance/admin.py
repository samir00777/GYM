from django.contrib import admin

from .models import (
    AccessPIN,
    CheckIn,
    KioskDevice,
    KioskPairingCode,
    OccupancySnapshot,
)


@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    list_display = (
        "member",
        "trial_pass",
        "branch",
        "method",
        "checked_in_at",
        "checked_out_at",
    )
    list_filter = ("method", "branch")
    search_fields = (
        "member__member_code",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "trial_pass__code",
    )
    list_select_related = ("member__user", "trial_pass", "branch")
    autocomplete_fields = ("member", "trial_pass")
    date_hierarchy = "checked_in_at"


@admin.register(AccessPIN)
class AccessPINAdmin(admin.ModelAdmin):
    """Shows who has a PIN. Only the member can set one."""

    list_display = ("member", "updated_at")
    list_filter = ("updated_at",)
    search_fields = (
        "member__member_code",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
    )
    list_select_related = ("member__user",)
    fields = ("member",)
    readonly_fields = ("member",)

    def has_add_permission(self, request):
        return False


@admin.register(OccupancySnapshot)
class OccupancySnapshotAdmin(admin.ModelAdmin):
    list_display = ("branch", "taken_at", "count")
    list_filter = ("branch",)
    search_fields = ("branch__name",)
    list_select_related = ("branch",)
    date_hierarchy = "taken_at"


@admin.register(KioskDevice)
class KioskDeviceAdmin(admin.ModelAdmin):
    """Only to look at. Tablets are connected in /attendance/kiosk/devices/."""

    list_display = ("name", "branch", "is_active", "last_seen_at", "created_by")
    list_filter = ("branch", "is_active")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(KioskPairingCode)
class KioskPairingCodeAdmin(admin.ModelAdmin):
    """Shows that a code is open. The code itself is not stored."""

    list_display = ("device", "expires_at")
    list_select_related = ("device__branch",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
