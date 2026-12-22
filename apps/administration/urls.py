from django.urls import path

from . import views

app_name = "administration"

urlpatterns = [
    path("", views.AdminDashboardView.as_view(), name="dashboard"),
    path("reports/revenue/", views.RevenueReportView.as_view(), name="revenue"),
    path(
        "reports/attendance/", views.AttendanceReportView.as_view(), name="attendance"
    ),
    path("reports/retention/", views.RetentionReportView.as_view(), name="retention"),
    path("reports/payroll/", views.PayrollReportView.as_view(), name="payroll"),
    path("reports/<str:report>/export/", views.ExportCSVView.as_view(), name="export"),
    path(
        "announcements/new/",
        views.AnnouncementCreateView.as_view(),
        name="announcement_create",
    ),
    path("equipment/", views.EquipmentListView.as_view(), name="equipment"),
    path(
        "equipment/report/",
        views.MaintenanceTicketCreateView.as_view(),
        name="ticket_create",
    ),
    path(
        "tickets/<int:pk>/resolve/",
        views.TicketResolveView.as_view(),
        name="ticket_resolve",
    ),
    path("roster/", views.StaffRosterView.as_view(), name="roster"),
    path("audit-log/", views.AuditLogListView.as_view(), name="audit_log"),
]
