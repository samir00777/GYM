from django.contrib import admin

from .models import (
    ClientAssignment,
    CoachCheckIn,
    Message,
    PTPackage,
    PTPurchase,
    PTSession,
    SessionNote,
)

PEOPLE_SEARCH = (
    "member__member_code",
    "member__user__email",
    "trainer__user__email",
)


@admin.register(PTPackage)
class PTPackageAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "trainer",
        "sessions_count",
        "validity_days",
        "price",
        "mode",
        "is_active",
    )
    list_filter = ("is_active", "mode", "includes_nutrition")
    search_fields = (
        "title",
        "trainer__user__email",
        "trainer__user__first_name",
        "trainer__user__last_name",
    )
    list_select_related = ("trainer__user",)


@admin.register(PTPurchase)
class PTPurchaseAdmin(admin.ModelAdmin):
    list_display = ("member", "package", "trainer", "sessions_used", "expires_on")
    list_filter = ("package", "expires_on")
    search_fields = PEOPLE_SEARCH
    list_select_related = ("member__user", "package", "trainer__user")
    autocomplete_fields = ("member", "payment")


@admin.register(PTSession)
class PTSessionAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "member", "trainer", "branch", "mode", "status")
    list_filter = ("status", "mode", "branch")
    search_fields = PEOPLE_SEARCH
    list_select_related = ("member__user", "trainer__user", "branch")
    autocomplete_fields = ("purchase", "member")
    date_hierarchy = "starts_at"


@admin.register(SessionNote)
class SessionNoteAdmin(admin.ModelAdmin):
    list_display = ("session", "member_rating", "next_focus")
    list_filter = ("member_rating",)
    search_fields = (
        "session__member__user__email",
        "session__member__user__first_name",
        "session__member__user__last_name",
        "summary",
    )
    list_select_related = ("session__member__user", "session__trainer__user")
    autocomplete_fields = ("session",)


@admin.register(ClientAssignment)
class ClientAssignmentAdmin(admin.ModelAdmin):
    list_display = ("member", "trainer", "program", "meal_plan", "is_active")
    list_filter = ("is_active", "trainer__branch")
    search_fields = PEOPLE_SEARCH
    list_select_related = ("member__user", "trainer__user", "program", "meal_plan")
    autocomplete_fields = ("member", "program", "meal_plan")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    """Shows who wrote to whom. The text and files stay private."""

    list_display = ("sender", "recipient", "is_read", "created_at")
    list_filter = ("is_read", "created_at")
    search_fields = ("sender__email", "recipient__email")
    list_select_related = ("sender", "recipient")
    fields = ("sender", "recipient", "is_read")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False


@admin.register(CoachCheckIn)
class CoachCheckInAdmin(admin.ModelAdmin):
    list_display = ("member", "trainer", "week_start", "weight_kg", "adherence")
    list_filter = ("week_start", "trainer__branch")
    search_fields = PEOPLE_SEARCH
    list_select_related = ("member__user", "trainer__user")
    autocomplete_fields = ("member",)
