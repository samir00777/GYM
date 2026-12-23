from django.contrib.auth import views as auth_views
from django.urls import include, path, reverse_lazy

from . import views

app_name = "accounts"

account_urls = [
    path("signup/", views.SignUpView.as_view(), name="signup"),
    path("login/", views.GainzLoginView.as_view(), name="login"),
    path("login/code/", views.LoginCodeView.as_view(), name="login_code"),
    path("logout/", views.GainzLogoutView.as_view(), name="logout"),
    path("logout/all/", views.LogoutEverywhereView.as_view(), name="logout_all"),
    path(
        "two-step/setup/", views.TwoFactorSetupView.as_view(), name="two_factor_setup"
    ),
    path(
        "two-step/verify/",
        views.TwoFactorVerifyView.as_view(),
        name="two_factor_verify",
    ),
    path("two-step/codes/", views.RecoveryCodesView.as_view(), name="two_factor_codes"),
    path("confirm/", views.ConfirmPasswordView.as_view(), name="confirm_password"),
    path("still-here/", views.StillHereView.as_view(), name="still_here"),
    path("invite/<str:token>/", views.AcceptInviteView.as_view(), name="accept_invite"),
    path("verify/<str:token>/", views.VerifyEmailView.as_view(), name="verify_email"),
    path("profile/", views.ProfileUpdateView.as_view(), name="profile"),
    path("dashboard/", views.DashboardRedirectView.as_view(), name="dashboard"),
    path(
        "password/change/",
        auth_views.PasswordChangeView.as_view(
            template_name="accounts/password_change.html",
            success_url=reverse_lazy("accounts:password_change_done"),
        ),
        name="password_change",
    ),
    path(
        "password/change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/password_change_done.html"
        ),
        name="password_change_done",
    ),
    path(
        "password/reset/",
        views.GainzPasswordResetView.as_view(
            template_name="accounts/password_reset.html",
            email_template_name="emails/password_reset.txt",
            html_email_template_name="emails/password_reset.html",
            subject_template_name="emails/password_reset_subject.txt",
            success_url=reverse_lazy("accounts:password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password/reset/sent/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "password/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy("accounts:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "password/reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
]

# "accounts/" and "staff/people/" share the name space, so this file is included at "".
urlpatterns = [
    path("accounts/", include(account_urls)),
    path("staff/people/", views.StaffListView.as_view(), name="staff"),
    path("staff/people/invite/", views.StaffInviteView.as_view(), name="staff_invite"),
    path("staff/people/<int:pk>/", views.StaffStateView.as_view(), name="staff_state"),
    path(
        "staff/people/invite/<int:pk>/cancel/",
        views.InviteCancelView.as_view(),
        name="invite_cancel",
    ),
]
