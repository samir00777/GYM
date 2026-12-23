from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.NotificationListView.as_view(), name="list"),
    path("read-all/", views.MarkAllReadView.as_view(), name="read_all"),
    path("bell/", views.NotificationBellView.as_view(), name="bell"),
    path("deliveries/", views.DeliveryListView.as_view(), name="deliveries"),
    path("preferences/", views.PreferenceUpdateView.as_view(), name="preferences"),
]
