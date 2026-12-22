from django.urls import path

from . import views

app_name = "exercises"

urlpatterns = [
    path("", views.ExerciseListView.as_view(), name="list"),
    path("body-map/", views.MuscleMapView.as_view(), name="muscle_map"),
    path("new/", views.CustomExerciseCreateView.as_view(), name="custom_create"),
    path("<slug:slug>/", views.ExerciseDetailView.as_view(), name="detail"),
]
