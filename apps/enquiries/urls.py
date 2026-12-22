from django.urls import path

from . import views

app_name = "enquiries"

urlpatterns = [
    path("", views.EnquiryCreateView.as_view(), name="create"),
    path("thanks/", views.EnquiryThanksView.as_view(), name="thanks"),
    path("trial/", views.TrialPassRequestView.as_view(), name="trial"),
    path("pipeline/", views.LeadPipelineView.as_view(), name="pipeline"),
    path("leads/<int:pk>/", views.LeadDetailView.as_view(), name="lead_detail"),
    path(
        "leads/<int:pk>/follow-up/",
        views.FollowUpCreateView.as_view(),
        name="follow_up",
    ),
    path("leads/<int:pk>/status/", views.LeadStatusUpdateView.as_view(), name="status"),
]
