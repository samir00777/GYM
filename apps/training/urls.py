from django.urls import path

from . import views

app_name = "training"

urlpatterns = [
    path("", views.PTPackageListView.as_view(), name="packages"),
    path("packages/<int:pk>/buy/", views.PTPurchaseView.as_view(), name="purchase"),
    path(
        "purchases/<int:pk>/request/",
        views.SessionRequestView.as_view(),
        name="session_request",
    ),
    path("sessions/", views.MySessionsView.as_view(), name="sessions"),
    path(
        "sessions/<int:pk>/action/",
        views.SessionActionView.as_view(),
        name="session_action",
    ),
    path(
        "sessions/<int:pk>/note/", views.SessionNoteView.as_view(), name="session_note"
    ),
    path("clients/", views.ClientListView.as_view(), name="clients"),
    path("clients/<int:pk>/", views.ClientDetailView.as_view(), name="client_detail"),
    path("clients/<int:pk>/assign/", views.AssignPlanView.as_view(), name="assign"),
    path("messages/", views.InboxView.as_view(), name="inbox"),
    path("messages/<int:pk>/", views.ConversationView.as_view(), name="conversation"),
    path("check-in/", views.CoachCheckInView.as_view(), name="checkin"),
]
