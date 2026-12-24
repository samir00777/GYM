"""Workout logger: admin site."""

from django.contrib import admin

from .models import PersonalRecord, RestTimerPreset, SetLog, WorkoutSession


@admin.register(WorkoutSession)
class WorkoutSessionAdmin(admin.ModelAdmin):
    list_display = ["title", "member", "started_at", "ended_at", "effort_points"]
    list_filter = ["started_at", "mood"]
    list_select_related = ["member__user"]
    search_fields = [
        "title",
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "member__member_code",
    ]
    autocomplete_fields = ["member", "program_day"]
    date_hierarchy = "started_at"


@admin.register(SetLog)
class SetLogAdmin(admin.ModelAdmin):
    list_display = ["exercise", "session", "set_type", "weight_kg", "reps", "is_pr"]
    list_filter = ["set_type", "is_pr"]
    list_select_related = ["exercise", "session"]
    search_fields = [
        "exercise__name",
        "session__member__user__email",
        "session__member__user__first_name",
        "session__member__user__last_name",
    ]
    autocomplete_fields = ["session"]
    autocomplete_fields = ["exercise"]


@admin.register(PersonalRecord)
class PersonalRecordAdmin(admin.ModelAdmin):
    list_display = ["member", "exercise", "record_type", "value", "achieved_on"]
    list_filter = ["record_type", "achieved_on"]
    list_select_related = ["member__user", "exercise"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "exercise__name",
    ]
    autocomplete_fields = ["member", "set_log"]
    autocomplete_fields = ["exercise"]


@admin.register(RestTimerPreset)
class RestTimerPresetAdmin(admin.ModelAdmin):
    list_display = ["member", "exercise", "seconds"]
    list_filter = ["seconds"]
    list_select_related = ["member__user", "exercise"]
    search_fields = [
        "member__user__email",
        "member__user__first_name",
        "member__user__last_name",
        "exercise__name",
    ]
    autocomplete_fields = ["member"]
    autocomplete_fields = ["exercise"]
