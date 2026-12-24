"""Fitness programs and workout of the day: admin site."""

from django.contrib import admin

from .models import (
    DailyWorkout,
    Program,
    ProgramCategory,
    ProgramDay,
    ProgramEnrollment,
    ProgramExercise,
    ProgramWeek,
    WODScore,
)


@admin.register(ProgramCategory)
class ProgramCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    list_filter = ["created_at"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "goal",
        "level",
        "days_per_week",
        "duration_weeks",
        "equipment",
        "author",
        "is_premium",
        "is_published",
    ]
    list_filter = ["is_published", "is_premium", "goal", "level", "equipment"]
    list_select_related = ["author"]
    search_fields = [
        "title",
        "summary",
        "author__email",
        "author__first_name",
        "author__last_name",
    ]
    prepopulated_fields = {"slug": ["title"]}
    autocomplete_fields = ["author", "generated_for"]


class ProgramDayInline(admin.TabularInline):
    model = ProgramDay
    extra = 0


@admin.register(ProgramWeek)
class ProgramWeekAdmin(admin.ModelAdmin):
    list_display = ["program", "week_number", "focus", "is_deload"]
    list_filter = ["is_deload"]
    list_select_related = ["program"]
    search_fields = ["program__title", "focus"]
    autocomplete_fields = ["program"]
    inlines = [ProgramDayInline]


class ProgramExerciseInline(admin.TabularInline):
    model = ProgramExercise
    fk_name = "day"
    extra = 0
    autocomplete_fields = ["exercise", "scaled_alternative"]


@admin.register(ProgramDay)
class ProgramDayAdmin(admin.ModelAdmin):
    list_display = ["title", "day_number", "week"]
    list_filter = ["day_number"]
    list_select_related = ["week__program"]
    search_fields = ["title", "week__program__title"]
    autocomplete_fields = ["week"]
    inlines = [ProgramExerciseInline]


@admin.register(ProgramExercise)
class ProgramExerciseAdmin(admin.ModelAdmin):
    list_display = ["exercise", "day", "order", "sets", "reps", "target_rir"]
    list_filter = ["exercise__primary_muscle"]
    list_select_related = ["exercise", "day"]
    search_fields = ["exercise__name", "day__title", "day__week__program__title"]
    autocomplete_fields = ["day"]
    autocomplete_fields = ["exercise", "scaled_alternative"]


@admin.register(ProgramEnrollment)
class ProgramEnrollmentAdmin(admin.ModelAdmin):
    list_display = ["member", "program", "start_date", "is_active"]
    list_filter = ["is_active", "start_date"]
    list_select_related = ["member__user", "program"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "member__member_code",
        "program__title",
    ]
    autocomplete_fields = ["member", "program"]


@admin.register(DailyWorkout)
class DailyWorkoutAdmin(admin.ModelAdmin):
    list_display = ["date", "title", "score_type", "time_cap"]
    list_filter = ["score_type", "date"]
    search_fields = ["title", "rx_version"]
    date_hierarchy = "date"


@admin.register(WODScore)
class WODScoreAdmin(admin.ModelAdmin):
    list_display = ["daily_workout", "member", "score", "is_rx"]
    list_filter = ["is_rx", "daily_workout__score_type"]
    list_select_related = ["daily_workout", "member__user"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "daily_workout__title",
    ]
    autocomplete_fields = ["daily_workout", "member"]
