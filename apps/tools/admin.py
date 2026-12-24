"""Fitness calculators: admin site."""

from django.contrib import admin

from .models import SavedCalculation


@admin.register(SavedCalculation)
class SavedCalculationAdmin(admin.ModelAdmin):
    list_display = ["user", "calculator", "created_at"]
    list_filter = ["calculator", "created_at"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]
    list_select_related = ["user"]
    autocomplete_fields = ["user"]
    readonly_fields = ["inputs", "result"]
