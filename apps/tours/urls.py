from django.urls import path

from . import views

app_name = "tours"

urlpatterns = [
    path("", views.TourSlotListView.as_view(), name="list"),
    path("virtual/", views.VirtualTourView.as_view(), name="virtual"),
    path("manage/", views.TourManageView.as_view(), name="manage"),
    path("manage/slots/new/", views.TourSlotCreateView.as_view(), name="slot_create"),
    path(
        "manage/<int:pk>/status/", views.TourStatusUpdateView.as_view(), name="status"
    ),
    path("slots/<int:pk>/book/", views.TourBookingCreateView.as_view(), name="book"),
    path(
        "booking/<str:code>/", views.TourConfirmationView.as_view(), name="confirmation"
    ),
    path("booking/<str:code>/tour.ics", views.TourICSView.as_view(), name="ics"),
    path(
        "booking/<str:code>/feedback/",
        views.TourFeedbackView.as_view(),
        name="feedback",
    ),
]
