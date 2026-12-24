from datetime import timedelta

from django.contrib import admin, messages

from . import services
from .models import (
    ClassBooking,
    ClassSchedule,
    ClassSession,
    ClassType,
    FacilityBooking,
    FacilitySlot,
    OnDemandVideo,
    Studio,
    WaitlistEntry,
)

MEMBER_SEARCH = (
    "member__member_code",
    "member__user__email",
    "member__user__first_name",
    "member__user__last_name",
)


@admin.register(ClassType)
class ClassTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "intensity", "duration_minutes", "calories_range", "colour")
    list_filter = ("intensity",)
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Studio)
class StudioAdmin(admin.ModelAdmin):
    list_display = ("name", "branch", "capacity")
    list_filter = ("branch",)
    search_fields = ("name", "branch__name")
    list_select_related = ("branch",)


@admin.register(ClassSchedule)
class ClassScheduleAdmin(admin.ModelAdmin):
    list_display = (
        "class_type",
        "studio",
        "trainer",
        "weekday",
        "start_time",
        "women_only",
        "is_active",
    )
    list_filter = ("is_active", "weekday", "women_only", "studio__branch")
    search_fields = ("class_type__name", "trainer__user__first_name")
    list_select_related = ("class_type", "studio__branch", "trainer__user")
    actions = ["create_sessions"]

    @admin.action(description="Create the sessions of the next 14 days")
    def create_sessions(self, request, queryset):
        made = sum(schedule.generate_sessions() for schedule in queryset)
        self.message_user(request, f"{made} sessions created.", messages.SUCCESS)


@admin.register(ClassSession)
class ClassSessionAdmin(admin.ModelAdmin):
    list_display = (
        "class_type",
        "studio",
        "trainer",
        "starts_at",
        "capacity",
        "is_online",
        "is_cancelled",
    )
    list_filter = ("is_cancelled", "is_online", "women_only", "studio__branch")
    search_fields = ("class_type__name", "trainer__user__first_name")
    list_select_related = ("class_type", "studio__branch", "trainer__user")
    date_hierarchy = "starts_at"
    readonly_fields = ("is_cancelled",)
    actions = ["cancel_sessions"]

    @admin.action(description="Cancel the classes and tell everyone who booked")
    def cancel_sessions(self, request, queryset):
        told = sum(services.cancel_session(session) for session in queryset)
        self.message_user(request, f"{told} bookings cancelled.", messages.SUCCESS)


@admin.register(ClassBooking)
class ClassBookingAdmin(admin.ModelAdmin):
    list_display = (
        "member",
        "session",
        "spot_label",
        "status",
        "used_credit",
        "is_late_cancel",
    )
    list_filter = ("status", "used_credit", "is_late_cancel")
    search_fields = (*MEMBER_SEARCH, "session__class_type__name")
    list_select_related = ("member__user", "session__class_type")
    autocomplete_fields = ("member", "session")


@admin.register(WaitlistEntry)
class WaitlistEntryAdmin(admin.ModelAdmin):
    list_display = ("member", "session", "position", "created_at")
    list_filter = ("session__class_type",)
    search_fields = MEMBER_SEARCH
    list_select_related = ("member__user", "session__class_type")
    autocomplete_fields = ("member", "session")


@admin.register(OnDemandVideo)
class OnDemandVideoAdmin(admin.ModelAdmin):
    list_display = ("title", "class_type", "level", "duration_minutes", "is_premium")
    list_filter = ("is_premium", "level", "class_type")
    search_fields = ("title",)
    list_select_related = ("class_type",)


@admin.register(FacilitySlot)
class FacilitySlotAdmin(admin.ModelAdmin):
    list_display = ("facility_type", "branch", "starts_at", "capacity")
    list_filter = ("facility_type", "branch")
    search_fields = ("branch__name",)
    list_select_related = ("branch",)
    date_hierarchy = "starts_at"
    actions = ["repeat_weekly"]

    @admin.action(description="Repeat the slots in each of the next 4 weeks")
    def repeat_weekly(self, request, queryset):
        made = 0
        for slot in queryset:
            for week in range(1, 5):
                _, created = FacilitySlot.objects.get_or_create(
                    branch=slot.branch,
                    facility_type=slot.facility_type,
                    starts_at=slot.starts_at + timedelta(weeks=week),
                    defaults={"capacity": slot.capacity},
                )
                made += created
        self.message_user(request, f"{made} slots created.", messages.SUCCESS)


@admin.register(FacilityBooking)
class FacilityBookingAdmin(admin.ModelAdmin):
    list_display = ("member", "slot", "status", "created_at")
    list_filter = ("status", "slot__facility_type", "slot__branch")
    search_fields = MEMBER_SEARCH
    list_select_related = ("member__user", "slot__branch")
    autocomplete_fields = ("member", "slot")
