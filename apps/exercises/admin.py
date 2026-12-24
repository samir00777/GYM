"""Exercise library: admin site."""

from django.contrib import admin

from .models import Equipment, Exercise, Muscle, MuscleGroup


@admin.register(MuscleGroup)
class MuscleGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "body_region", "svg_id"]
    list_filter = ["body_region"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Muscle)
class MuscleAdmin(admin.ModelAdmin):
    list_display = ["name", "latin", "group", "layer", "order"]
    list_filter = ["layer", "group"]
    list_select_related = ["group"]
    search_fields = ["name", "latin"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    list_display = ["name", "icon"]
    list_filter = ["created_at"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "primary_muscle",
        "mechanics",
        "force",
        "difficulty",
        "is_custom",
        "created_by",
    ]
    list_filter = ["primary_muscle", "equipment", "difficulty", "force", "is_custom"]
    list_select_related = ["primary_muscle", "created_by"]
    search_fields = ["name", "instructions"]
    prepopulated_fields = {"slug": ["name"]}
    autocomplete_fields = [
        "primary_muscle",
        "targets",
        "assists",
        "synergists",
        "stabilizers",
        "equipment",
    ]
    autocomplete_fields = ["created_by"]
