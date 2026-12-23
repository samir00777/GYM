from django.urls import path

from . import views

app_name = "members"

urlpatterns = [
    path("", views.MemberDashboardView.as_view(), name="dashboard"),
    path("profile/", views.MemberProfileView.as_view(), name="profile"),
    path("profile/edit/", views.MemberProfileUpdateView.as_view(), name="profile_edit"),
    path("goals/new/", views.GoalCreateView.as_view(), name="goal_create"),
    path("health/", views.HealthDeclarationView.as_view(), name="health"),
    path("code/", views.CheckInCodeView.as_view(), name="checkin_code"),
    path("privacy/", views.PrivacyView.as_view(), name="privacy"),
    path("guardian/", views.GuardianConsentView.as_view(), name="guardian"),
    path("qr.svg", views.MemberQRCodeView.as_view(), name="qr"),
    path("data/export/", views.DataExportView.as_view(), name="data_export"),
    path("account/delete/", views.DeleteAccountView.as_view(), name="delete_account"),
    path("staff/", views.MemberListView.as_view(), name="list"),
    path("staff/<int:pk>/", views.MemberStaffDetailView.as_view(), name="staff_detail"),
    path("staff/<int:pk>/card/", views.MemberCardView.as_view(), name="card"),
    path("staff/<int:pk>/papers/", views.MemberPapersView.as_view(), name="papers"),
]
