from django.urls import path

from . import views

app_name = "workouts"

urlpatterns = [
    path("start/", views.StartWorkoutView.as_view(), name="start"),
    path("history/", views.WorkoutHistoryView.as_view(), name="history"),
    path("records/", views.PersonalRecordsView.as_view(), name="records"),
    path("sync/", views.OfflineSyncView.as_view(), name="sync"),
    path("<int:pk>/", views.WorkoutLoggerView.as_view(), name="logger"),
    path("<int:pk>/sets/", views.AddSetView.as_view(), name="add_set"),
    path("<int:pk>/finish/", views.FinishWorkoutView.as_view(), name="finish"),
    path("<int:pk>/summary/", views.WorkoutSummaryView.as_view(), name="summary"),
]
