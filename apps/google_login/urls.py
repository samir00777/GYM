from django.urls import path

from . import views

app_name = "google_login"

urlpatterns = [
    path("start/", views.StartView.as_view(), name="start"),
    path("callback/", views.CallbackView.as_view(), name="callback"),
    path("finish/", views.FinishView.as_view(), name="finish"),
    path("password/", views.SetPasswordView.as_view(), name="set_password"),
    path("disconnect/", views.DisconnectView.as_view(), name="disconnect"),
]
