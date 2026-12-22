from django.urls import path

from . import views

app_name = "classes"

urlpatterns = [
    path("", views.ClassScheduleView.as_view(), name="schedule"),
    path("<int:pk>/", views.ClassSessionDetailView.as_view(), name="session_detail"),
    path("<int:pk>/book/", views.BookClassView.as_view(), name="book"),
    path("<int:pk>/roster/", views.ClassRosterView.as_view(), name="roster"),
    path("bookings/", views.MyBookingsView.as_view(), name="my_bookings"),
    path("bookings/<int:pk>/cancel/", views.CancelBookingView.as_view(), name="cancel"),
    path("videos/", views.OnDemandListView.as_view(), name="videos"),
    path("videos/<int:pk>/", views.OnDemandDetailView.as_view(), name="video_detail"),
    path("recovery/", views.FacilityBookingView.as_view(), name="facilities"),
]
