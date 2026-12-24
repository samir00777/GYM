"""Fitness tests, posture and rehab: admin site."""

from django.contrib import admin

from .models import (
    FitnessAssessment,
    InjuryRecord,
    PainCheckIn,
    PostureAssessment,
    RehabExercise,
    RehabPlan,
)

MEMBER_SEARCH = [
    "member__user__first_name",
    "member__user__last_name",
    "member__user__email",
    "member__member_code",
]


@admin.register(FitnessAssessment)
class FitnessAssessmentAdmin(admin.ModelAdmin):
    list_display = ["member", "date", "assessor", "blood_pressure", "fitness_score"]
    list_filter = ["date"]
    search_fields = MEMBER_SEARCH
    list_select_related = ["member__user", "assessor__user"]
    autocomplete_fields = ["member", "assessor"]
    date_hierarchy = "date"


@admin.register(PostureAssessment)
class PostureAssessmentAdmin(admin.ModelAdmin):
    list_display = ["member", "date", "method", "assessor", "severity"]
    list_filter = ["method", "date"]
    search_fields = MEMBER_SEARCH
    list_select_related = ["member__user", "assessor__user"]
    autocomplete_fields = ["member", "assessor"]


@admin.register(InjuryRecord)
class InjuryRecordAdmin(admin.ModelAdmin):
    list_display = [
        "member",
        "muscle_group",
        "pain_level",
        "started_on",
        "is_active",
        "cleared_by",
    ]
    list_filter = ["is_active", "muscle_group"]
    search_fields = [*MEMBER_SEARCH, "description"]
    list_select_related = ["member__user", "muscle_group", "cleared_by"]
    autocomplete_fields = ["member", "cleared_by"]


class RehabExerciseInline(admin.TabularInline):
    model = RehabExercise
    extra = 0
    autocomplete_fields = ["exercise"]


@admin.register(RehabPlan)
class RehabPlanAdmin(admin.ModelAdmin):
    list_display = [
        "member",
        "injury",
        "created_by",
        "start_date",
        "weeks",
        "progress_percent",
    ]
    list_filter = ["start_date"]
    search_fields = MEMBER_SEARCH
    list_select_related = ["member__user", "injury__muscle_group", "created_by"]
    autocomplete_fields = ["member", "injury", "created_by"]
    inlines = [RehabExerciseInline]


@admin.register(RehabExercise)
class RehabExerciseAdmin(admin.ModelAdmin):
    list_display = ["exercise", "plan", "sets", "reps", "times_per_week", "order"]
    list_filter = ["times_per_week"]
    search_fields = [
        "exercise__name",
        "plan__member__user__email",
        "plan__member__user__first_name",
        "plan__member__user__last_name",
    ]
    list_select_related = [
        "exercise",
        "plan__member__user",
        "plan__injury__muscle_group",
    ]
    autocomplete_fields = ["plan", "exercise"]


@admin.register(PainCheckIn)
class PainCheckInAdmin(admin.ModelAdmin):
    list_display = ["member", "injury", "date", "pain_level"]
    list_filter = ["date", "pain_level"]
    search_fields = MEMBER_SEARCH
    list_select_related = ["member__user", "injury__muscle_group"]
    autocomplete_fields = ["member", "injury"]
