from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("signup/", views.SignUpView.as_view(), name="signup"),
    path("login/", views.GainzLoginView.as_view(), name="login"),
    path("logout/", views.GainzLogoutView.as_view(), name="logout"),
    path("verify/<str:token>/", views.VerifyEmailView.as_view(), name="verify_email"),
    path("profile/", views.ProfileUpdateView.as_view(), name="profile"),
    path("dashboard/", views.DashboardRedirectView.as_view(), name="dashboard"),
]
