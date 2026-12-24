"""Food diary, meal plans and targets: admin site."""

from django.contrib import admin

from .models import (
    Food,
    FoodLog,
    MealPlan,
    MealPlanItem,
    NutritionTarget,
    Recipe,
    WaterLog,
)

MEMBER_SEARCH = [
    "member__user__first_name",
    "member__user__last_name",
    "member__user__email",
    "member__member_code",
]


@admin.register(Food)
class FoodAdmin(admin.ModelAdmin):
    """Barcodes are typed in the list, one per packaged food the gym knows."""

    list_display = [
        "name",
        "name_hi",
        "serving_size",
        "serving_unit",
        "calories",
        "protein_g",
        "barcode",
        "is_veg",
        "is_jain",
    ]
    list_editable = ["barcode"]
    list_filter = ["is_veg", "is_jain", "is_indian"]
    search_fields = ["name", "name_hi", "barcode"]


@admin.register(FoodLog)
class FoodLogAdmin(admin.ModelAdmin):
    list_display = ["member", "date", "meal", "food", "quantity"]
    list_filter = ["meal", "date"]
    search_fields = [*MEMBER_SEARCH, "food__name"]
    list_select_related = ["member__user", "food"]
    autocomplete_fields = ["member"]
    autocomplete_fields = ["food"]


@admin.register(NutritionTarget)
class NutritionTargetAdmin(admin.ModelAdmin):
    list_display = ["member", "calories", "protein_g", "carbs_g", "fat_g", "water_ml"]
    list_filter = ["updated_at"]
    search_fields = MEMBER_SEARCH
    list_select_related = ["member__user"]
    autocomplete_fields = ["member"]


class MealPlanItemInline(admin.TabularInline):
    model = MealPlanItem
    extra = 3
    autocomplete_fields = ["food", "recipe"]


@admin.register(MealPlan)
class MealPlanAdmin(admin.ModelAdmin):
    list_display = ["title", "diet_type", "goal", "calories", "author", "is_published"]
    list_filter = ["is_published", "diet_type", "goal"]
    search_fields = ["title", "description"]
    list_select_related = ["author"]
    autocomplete_fields = ["author"]
    prepopulated_fields = {"slug": ["title"]}
    inlines = [MealPlanItemInline]


@admin.register(MealPlanItem)
class MealPlanItemAdmin(admin.ModelAdmin):
    list_display = ["meal_plan", "day", "meal", "food", "recipe", "quantity"]
    list_filter = ["meal", "meal_plan"]
    search_fields = ["meal_plan__title", "food__name", "recipe__title"]
    list_select_related = ["meal_plan", "food", "recipe"]
    autocomplete_fields = ["meal_plan", "food", "recipe"]


@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    list_display = ["title", "calories", "protein_g", "prep_minutes"]
    list_filter = ["created_at"]
    search_fields = ["title", "ingredients"]
    prepopulated_fields = {"slug": ["title"]}


@admin.register(WaterLog)
class WaterLogAdmin(admin.ModelAdmin):
    list_display = ["member", "date", "ml"]
    list_filter = ["date"]
    search_fields = MEMBER_SEARCH
    list_select_related = ["member__user"]
    autocomplete_fields = ["member"]
