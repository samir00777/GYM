from django.urls import path

from . import views

app_name = "nutrition"

urlpatterns = [
    path("", views.FoodDiaryView.as_view(), name="diary"),
    path("foods/", views.FoodSearchView.as_view(), name="food_search"),
    path("log/", views.AddFoodLogView.as_view(), name="add_food"),
    path("barcode/", views.BarcodeLookupView.as_view(), name="barcode"),
    path("photo/", views.MealPhotoLogView.as_view(), name="meal_photo"),
    path("plans/", views.MealPlanListView.as_view(), name="meal_plans"),
    path(
        "plans/<slug:slug>/",
        views.MealPlanDetailView.as_view(),
        name="meal_plan_detail",
    ),
    path(
        "recipes/<slug:slug>/", views.RecipeDetailView.as_view(), name="recipe_detail"
    ),
    path("targets/", views.NutritionTargetView.as_view(), name="targets"),
    path("assistant/", views.NutritionAssistantView.as_view(), name="assistant"),
]
