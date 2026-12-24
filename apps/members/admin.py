"""Member profile and dashboard: admin."""

from django.contrib import admin

from .models import (
    FitnessGoal,
    GuardianConsent,
    HealthDeclaration,
    MemberNote,
    MemberProfile,
)


@admin.register(MemberProfile)
class MemberProfileAdmin(admin.ModelAdmin):
    list_display = (
        "member_code",
        "user",
        "branch",
        "goal",
        "experience_level",
        "joined_on",
    )
    list_filter = ("branch", "goal", "experience_level", "joined_on")
    search_fields = (
        "member_code",
        "user__email",
        "user__first_name",
        "user__last_name",
        "user__phone",
    )
    list_select_related = ("user", "branch")
    autocomplete_fields = ("user",)
    readonly_fields = ("member_code", "referral_code")
    date_hierarchy = "joined_on"


@admin.register(FitnessGoal)
class FitnessGoalAdmin(admin.ModelAdmin):
    list_display = (
        "member",
        "goal_type",
        "start_value",
        "target_value",
        "unit",
        "target_date",
        "achieved",
    )
    list_filter = ("goal_type", "achieved")
    search_fields = (
        "member__member_code",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
    )
    list_select_related = ("member__user",)
    autocomplete_fields = ("member",)


@admin.register(HealthDeclaration)
class HealthDeclarationAdmin(admin.ModelAdmin):
    """Signed documents: they can be read here, not changed."""

    list_display = ("member", "signed_name", "signed_at", "has_risk", "waiver_accepted")
    list_filter = ("has_risk", "signed_at")
    search_fields = (
        "member__member_code",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "signed_name",
    )
    list_select_related = ("member__user",)
    readonly_fields = (
        "member",
        "answers",
        "has_risk",
        "waiver_accepted",
        "signed_name",
        "signed_at",
        "ip_address",
    )

    def has_add_permission(self, request):
        return False


@admin.register(MemberNote)
class MemberNoteAdmin(admin.ModelAdmin):
    list_display = ("member", "note", "author", "created_at")
    list_filter = ("created_at",)
    search_fields = (
        "note",
        "member__member_code",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
    )
    list_select_related = ("member__user", "author")
    autocomplete_fields = ("member", "author")


@admin.register(GuardianConsent)
class GuardianConsentAdmin(admin.ModelAdmin):
    list_display = ("member", "name", "relation", "phone", "signed_at", "confirmed_at")
    list_filter = ("relation",)
    list_select_related = ("member__user",)
    search_fields = (
        "name",
        "phone",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
    )
    autocomplete_fields = ("member", "confirmed_by")
