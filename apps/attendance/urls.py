from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("", views.MyAttendanceView.as_view(), name="my_attendance"),
    path("scan/", views.QRScanView.as_view(), name="scan"),
    path("scan/check-in/", views.QRCheckInView.as_view(), name="qr_checkin"),
    path("kiosk/", views.KioskCheckInView.as_view(), name="kiosk"),
    path("kiosk/ping/", views.KioskPingView.as_view(), name="kiosk_ping"),
    path("kiosk/pair/", views.KioskPairView.as_view(), name="kiosk_pair"),
    path("kiosk/devices/", views.KioskDeviceListView.as_view(), name="kiosk_devices"),
    path("manual/", views.ManualCheckInView.as_view(), name="manual"),
    path("crowd/", views.CrowdMeterView.as_view(), name="crowd"),
]
