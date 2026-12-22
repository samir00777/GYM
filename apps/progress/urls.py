from django.urls import path

from . import views

app_name = "progress"

urlpatterns = [
    path("", views.ProgressDashboardView.as_view(), name="dashboard"),
    path(
        "measurements/new/",
        views.MeasurementCreateView.as_view(),
        name="measurement_create",
    ),
    path("photos/new/", views.PhotoUploadView.as_view(), name="photo_upload"),
    path("photos/compare/", views.PhotoCompareView.as_view(), name="photo_compare"),
    path("habits/", views.HabitTrackerView.as_view(), name="habits"),
    path("strength/", views.StrengthLevelView.as_view(), name="strength"),
    path("import/", views.WearableImportView.as_view(), name="wearable_import"),
    path("recap/", views.MonthlyRecapView.as_view(), name="recap"),
]
