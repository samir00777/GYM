"""Body progress and habits: admin site."""

from django.contrib import admin

from .models import BodyMeasurement, Habit, HabitLog, ProgressPhoto, StrengthStandard

MEMBER_SEARCH = ["member__user__email", "member__member_code"]


@admin.register(BodyMeasurement)
class BodyMeasurementAdmin(admin.ModelAdmin):
    list_display = ["member", "date", "weight_kg", "body_fat_percent", "waist_cm"]
    list_filter = ["date"]
    list_select_related = ["member__user"]
    search_fields = MEMBER_SEARCH
    raw_id_fields = ["member"]


@admin.register(ProgressPhoto)
class ProgressPhotoAdmin(admin.ModelAdmin):
    """Photos are private: staff can see that one exists and delete it, never view it."""

    list_display = ["member", "date", "pose"]
    list_filter = ["pose", "date"]
    list_select_related = ["member__user"]
    search_fields = MEMBER_SEARCH
    fields = readonly_fields = ["member", "date", "pose"]

    def has_add_permission(self, request):
        return False


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ["name", "member", "target", "unit"]
    list_filter = ["unit"]
    list_select_related = ["member__user"]
    search_fields = ["name", *MEMBER_SEARCH]
    raw_id_fields = ["member"]


@admin.register(HabitLog)
class HabitLogAdmin(admin.ModelAdmin):
    list_display = ["habit", "date", "value"]
    list_filter = ["date"]
    list_select_related = ["habit"]
    search_fields = ["habit__name", "habit__member__user__email"]
    raw_id_fields = ["habit"]


@admin.register(StrengthStandard)
class StrengthStandardAdmin(admin.ModelAdmin):
    list_display = [
        "exercise",
        "gender",
        "bodyweight_kg",
        "beginner",
        "novice",
        "intermediate",
        "advanced",
        "elite",
    ]
    list_filter = ["gender", "exercise"]
    list_select_related = ["exercise"]
    search_fields = ["exercise__name"]
    autocomplete_fields = ["exercise"]
