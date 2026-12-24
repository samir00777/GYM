"""The admin site at /admin/. It is Django's admin with our menu, pages and design.

Rights, password checks and the history of each record stay the ones of Django, and the
second login step and the 30-minute rule of the website count here too.
"""

from functools import update_wrapper

from django.contrib import admin
from django.http import HttpRequest
from django.urls import path
from django.utils import translation

from apps.administration.services import without_samples

SHOW_SAMPLES = "panel_show_samples"


class PanelSite(admin.AdminSite):
    enable_nav_sidebar = False  # We have a menu of our own.

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .actions import export_csv

        self.add_action(export_csv, "export_csv")

    def has_permission(self, request: HttpRequest) -> bool:
        """The figures cover the whole gym, so other staff stay in the staff area."""
        user = request.user
        is_admin = user.is_superuser or getattr(user, "role", "") == "ADMIN"
        return super().has_permission(request) and is_admin

    def admin_view(self, view, cacheable=False):
        """Every page of the panel: in English, and with or without sample sales."""
        inner = super().admin_view(view, cacheable)

        def wrapper(request: HttpRequest, *args, **kwargs):
            leave_out = not request.session.get(SHOW_SAMPLES, False)
            with translation.override("en"), without_samples(leave_out):
                response = inner(request, *args, **kwargs)
                if not getattr(response, "is_rendered", True):
                    response.render()
                return response

        return update_wrapper(wrapper, inner)

    def get_urls(self):
        from . import views

        def page(address, view, name, **options):
            handler = self.admin_view(view.as_view(site=self, **options))
            return path(address, handler, name=name)

        return [
            page("sales/", views.SalesView, "sales"),
            page("search/", views.SearchView, "search"),
            page("tasks/add/", views.TaskAddView, "task_add"),
            page("tasks/<int:pk>/", views.TaskChangeView, "task_change"),
            page("cards/", views.CardView, "cards"),
            page("sample-data/", views.SampleDataView, "samples"),
            page(
                "reports/attendance/", views.AttendanceReportPage, "report_attendance"
            ),
            page("reports/retention/", views.RetentionReportPage, "report_retention"),
            page("reports/payroll/", views.PayrollReportPage, "report_payroll"),
            page("reports/<slug:report>/export/", views.ExportView, "report_export"),
            *super().get_urls(),
        ]

    def each_context(self, request):
        from .menu import build_menu
        from .services import menu_badges

        context = super().each_context(request)
        user = request.user
        if context["has_permission"]:
            context["panel_menu"] = build_menu(
                context["available_apps"], request.path, menu_badges(user)
            )
            context["panel_notes"] = user.notifications.all()[:5]
        return context

    def index(self, request, extra_context=None):
        from .views import OverviewView

        return OverviewView.as_view(site=self)(request)

    def logout(self, request, extra_context=None):
        from apps.accounts.views import GainzLogoutView

        return GainzLogoutView.as_view(next_page="admin:login")(request)
