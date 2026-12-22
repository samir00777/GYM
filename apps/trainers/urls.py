from django.urls import path

from . import views

app_name = "trainers"

urlpatterns = [
    path("", views.TrainerListView.as_view(), name="list"),
    path("dashboard/", views.TrainerDashboardView.as_view(), name="dashboard"),
    path(
        "profile/edit/", views.TrainerProfileUpdateView.as_view(), name="profile_edit"
    ),
    path("availability/", views.AvailabilityManageView.as_view(), name="availability"),
    path("<slug:slug>/", views.TrainerDetailView.as_view(), name="detail"),
    path("<slug:slug>/review/", views.TrainerReviewCreateView.as_view(), name="review"),
]
