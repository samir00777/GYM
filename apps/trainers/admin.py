"""Trainer directory and profiles: admin."""

from django.contrib import admin

from .models import (
    Certification,
    Specialization,
    TrainerAvailability,
    TrainerProfile,
    TrainerReview,
)


@admin.register(Specialization)
class SpecializationAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "icon")
    list_filter = ("created_at",)
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(TrainerProfile)
class TrainerProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "branch",
        "level",
        "hourly_rate",
        "rating_avg",
        "rating_count",
        "is_accepting_clients",
    )
    list_filter = ("branch", "level", "is_accepting_clients", "specializations")
    search_fields = ("user__first_name", "user__last_name", "user__email", "slug")
    list_select_related = ("user", "branch")
    autocomplete_fields = ("user",)
    filter_horizontal = ("specializations",)
    readonly_fields = ("rating_avg", "rating_count")


@admin.register(Certification)
class CertificationAdmin(admin.ModelAdmin):
    list_display = ("title", "issuer", "year", "trainer")
    list_filter = ("year", "issuer")
    search_fields = ("title", "issuer", "trainer__user__first_name")
    list_select_related = ("trainer__user",)
    autocomplete_fields = ("trainer",)


@admin.register(TrainerAvailability)
class TrainerAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("trainer", "weekday", "start_time", "end_time", "branch")
    list_filter = ("weekday", "branch")
    search_fields = ("trainer__user__first_name", "trainer__user__last_name")
    list_select_related = ("trainer__user", "branch")
    autocomplete_fields = ("trainer",)


@admin.register(TrainerReview)
class TrainerReviewAdmin(admin.ModelAdmin):
    """Reviews are hidden or shown here; the average follows by itself."""

    list_display = ("trainer", "member", "rating", "is_approved", "created_at")
    list_filter = ("is_approved", "rating")
    list_editable = ("is_approved",)
    search_fields = ("comment", "trainer__user__first_name", "member__member_code")
    list_select_related = ("trainer__user", "member__user")
    autocomplete_fields = ("trainer", "member")
