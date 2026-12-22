from django.urls import path

from . import views

app_name = "assessments"

urlpatterns = [
    path("", views.AssessmentListView.as_view(), name="list"),
    path(
        "fitness/new/",
        views.FitnessAssessmentCreateView.as_view(),
        name="fitness_create",
    ),
    path("posture/", views.PostureCheckView.as_view(), name="posture"),
    path("posture/<int:pk>/", views.PostureReportView.as_view(), name="posture_report"),
    path("injuries/new/", views.InjuryReportView.as_view(), name="injury_report"),
    path(
        "injuries/<int:pk>/pain/", views.PainCheckInView.as_view(), name="pain_checkin"
    ),
    path(
        "injuries/<int:pk>/clear/",
        views.InjuryResolveView.as_view(),
        name="injury_resolve",
    ),
    path("rehab/new/", views.RehabPlanCreateView.as_view(), name="rehab_create"),
    path("rehab/<int:pk>/", views.RehabPlanDetailView.as_view(), name="rehab_detail"),
]
