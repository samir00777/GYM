from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import (
    CreateView,
    FormView,
    ListView,
    TemplateView,
    View,
)

from apps.core.mixins import (
    BranchScopedMixin,
    RoleRequiredMixin,
    StaffRequiredMixin,
)
from apps.core.models import Branch
from apps.core.utils import day_from_param

from . import services
from .forms import (
    AnnouncementForm,
    AuditFilterForm,
    MaintenanceTicketForm,
    ReportFilterForm,
    StaffShiftForm,
    default_period,
)
from .models import (
    Announcement,
    AuditLog,
    EquipmentAsset,
    MaintenanceTicket,
    ReportExport,
    StaffShift,
)

PAGE_SIZE = 12


class ManagerRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("BRANCH_MANAGER", "ADMIN")


class BranchChoiceMixin:
    """Adds ?branch= for admins; everybody else keeps their own branch."""

    def chosen_branch(self):
        value = self.request.GET.get("branch", "")
        if self.request.user.role != "ADMIN" or not value.isdecimal():
            return None
        return Branch.objects.filter(pk=value).first()

    def scope(self):
        return services.branch_scope(self.request.user, self.chosen_branch())

    def branch_context(self) -> dict:
        user = self.request.user
        is_admin = user.role == "ADMIN"
        return {
            "branches": Branch.objects.all() if is_admin else None,
            "chosen_branch": self.chosen_branch() if is_admin else user.home_branch,
        }


def chart(name: str, rows: list[dict], key: str, *, money: bool = False) -> dict:
    """What static/js/administration-charts.js needs for one bar chart."""
    return {
        "name": name,
        "labels": [row["label"] for row in rows],
        "values": [float(row[key] or 0) for row in rows],
        "money": money,
    }


class AdminDashboardView(StaffRequiredMixin, BranchChoiceMixin, TemplateView):
    template_name = "administration/dashboard.html"

    def get_context_data(self, **kwargs):
        today = timezone.localdate()
        start = today - timedelta(days=13)
        scope = self.scope()
        with_money = self.request.user.role != "FRONT_DESK"
        visits = services.visits_by_period(start, today, scope, "day")
        page = Paginator(services.churn_risk_members(scope), PAGE_SIZE).get_page(
            self.request.GET.get("page")
        )
        context = super().get_context_data(
            kpis=services.kpi_summary(scope, with_money=with_money),
            with_money=with_money,
            visits=visits,
            visits_chart=chart("Check-ins", visits, "count"),
            page_obj=page,
            at_risk=[services.risk_row(member) for member in page],
            announcements=services.live_announcements(self.request.user),
            todo=services.dashboard_tasks(self.request.user),
            **self.branch_context(),
            **kwargs,
        )
        if with_money:
            revenue = services.revenue_by_period(start, today, scope, "day")
            context["revenue"] = revenue
            context["revenue_chart"] = chart("Revenue", revenue, "net", money=True)
        return context


class ReportView(ManagerRequiredMixin, FormView):
    """A report whose filter form arrives by GET, so its address can be shared."""

    form_class = ReportFilterForm
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        form = self.get_form()
        return self.form_valid(form) if form.is_valid() else self.form_invalid(form)

    def get_form_kwargs(self):
        return {
            "data": {**default_period(), **self.request.GET.dict()},
            "user": self.request.user,
        }

    def period(self, form) -> tuple:
        data = form.cleaned_data
        return (
            data["date_from"],
            data["date_to"],
            services.branch_scope(self.request.user, data.get("branch")),
        )


class RevenueReportView(ReportView):
    template_name = "administration/revenue.html"

    def form_valid(self, form):
        start, end, scope = self.period(form)
        rows = services.revenue_by_period(start, end, scope)
        context = self.get_context_data(
            form=form,
            rows=rows,
            chart=chart("Revenue after refunds", rows, "net", money=True),
            purposes=services.revenue_by_purpose(start, end, scope),
            total=sum(row["amount"] for row in rows),
            refunds=sum(row["refunds"] for row in rows),
            net=sum(row["net"] for row in rows),
            gst=sum(row["gst"] for row in rows),
            count=sum(row["count"] for row in rows),
        )
        return self.render_to_response(context)


class AttendanceReportView(ReportView):
    template_name = "administration/attendance.html"

    def form_valid(self, form):
        start, end, scope = self.period(form)
        rows = services.visits_by_period(start, end, scope)
        context = self.get_context_data(
            form=form,
            rows=rows,
            chart=chart("Check-ins", rows, "count"),
            summary=services.attendance_summary(start, end, scope),
        )
        return self.render_to_response(context)


class RetentionReportView(ManagerRequiredMixin, BranchChoiceMixin, TemplateView):
    template_name = "administration/retention.html"

    def get_context_data(self, **kwargs):
        rows = services.retention_by_month(6, self.scope())
        known = [row for row in rows if row["percent"] is not None]
        return super().get_context_data(
            rows=rows,
            has_data=bool(known),
            chart=chart("Members kept, %", known, "percent"),
            **self.branch_context(),
            **kwargs,
        )


class PayrollMixin(BranchChoiceMixin):
    """Reads ?month=2026-12 and offers the last twelve months."""

    def months(self) -> list[date]:
        months = [timezone.localdate().replace(day=1)]
        while len(months) < 12:
            months.append((months[-1] - timedelta(days=1)).replace(day=1))
        return months

    def month_range(self) -> tuple[date, date]:
        months = self.months()
        chosen = self.request.GET.get("month", "")
        start = next((m for m in months if f"{m:%Y-%m}" == chosen), months[0])
        end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return start, end


class PayrollReportView(ManagerRequiredMixin, PayrollMixin, TemplateView):
    template_name = "administration/payroll.html"

    def get_context_data(self, **kwargs):
        start, end = self.month_range()
        rows = services.payroll_rows(start, end, self.scope())
        return super().get_context_data(
            month=start,
            months=self.months(),
            rows=rows,
            total=sum(row["total"] for row in rows),
            shifts=services.shift_hours(start, end, self.scope()),
            **self.branch_context(),
            **kwargs,
        )


class ExportCSVView(ManagerRequiredMixin, PayrollMixin, View):
    """Streams one report as CSV, with the same filters as its page."""

    def get(self, request, report):
        builder = {
            "revenue": self.revenue,
            "attendance": self.attendance,
            "retention": self.retention,
            "payroll": self.payroll,
            "at-risk": self.at_risk,
        }.get(report)
        if builder is None:
            raise Http404("There is no such report.")
        result = builder()
        if isinstance(result, HttpResponseRedirect):
            return result
        rows, columns, params = result
        export = ReportExport.objects.create(
            requested_by=request.user, report_type=report, params=params
        )
        services.log_action(
            "EXPORT", "ReportExport", export.pk, {"report": report, **params}
        )
        filename = f"gainzfit-{report}-{timezone.localdate():%Y-%m-%d}.csv"
        return services.export_queryset_csv(rows, columns, filename)

    def branch_params(self) -> dict:
        branch = self.branch_context()["chosen_branch"]
        everything = "All" if self.request.user.role == "ADMIN" else "None"
        return {"branch": branch.name if branch else everything}

    def dated(self, page: str):
        """The filled-in filter form, or a redirect to the page that shows the error."""
        form = ReportFilterForm(
            {**default_period(), **self.request.GET.dict()}, user=self.request.user
        )
        if not form.is_valid():
            return None, redirect(f"{reverse(page)}?{self.request.GET.urlencode()}")
        data = form.cleaned_data
        return data, {
            **self.branch_params(),
            "date_from": data["date_from"].isoformat(),
            "date_to": data["date_to"].isoformat(),
        }

    def revenue(self):
        data, params = self.dated("administration:revenue")
        if data is None:
            return params
        rows = (
            services.paid_payments(data["date_from"], data["date_to"], self.scope())
            .select_related("member__user", "branch")
            .order_by("paid_at", "pk")
        )
        columns = [
            ("Paid at", lambda p: p.paid_at),
            ("For", lambda p: p.get_purpose_display()),
            ("Method", lambda p: p.get_method_display()),
            ("Amount", lambda p: p.amount),
            ("GST in amount", lambda p: p.gst_amount),
            ("Paid back so far", lambda p: p.refunded_amount),
            ("Member code", lambda p: p.member.member_code if p.member else ""),
            ("Member", lambda p: p.member.user if p.member else ""),
            ("Branch", lambda p: p.branch or ""),
        ]
        return rows, columns, params

    def attendance(self):
        data, params = self.dated("administration:attendance")
        if data is None:
            return params
        rows = (
            services.visits(data["date_from"], data["date_to"], self.scope())
            .select_related("member__user", "trial_pass", "branch")
            .order_by("checked_in_at", "pk")
        )
        columns = [
            ("Checked in", lambda c: c.checked_in_at),
            ("Checked out", lambda c: c.checked_out_at),
            ("Member code", lambda c: c.member.member_code if c.member else ""),
            ("Member", lambda c: c.member.user if c.member else "Trial visitor"),
            ("Method", lambda c: c.get_method_display()),
            ("Branch", lambda c: c.branch),
        ]
        return rows, columns, params

    def retention(self):
        columns = [
            ("Month", lambda r: r["label"]),
            ("Members at the start", lambda r: r["at_start"]),
            ("Still members at the end", lambda r: r["kept"]),
            ("Left", lambda r: r["left"]),
            ("Joined", lambda r: r["joined"]),
            ("Retention percent", lambda r: r["percent"]),
        ]
        rows = services.retention_by_month(6, self.scope())
        return rows, columns, self.branch_params()

    def payroll(self):
        start, end = self.month_range()
        columns = [
            ("Trainer", lambda r: r["trainer"]),
            ("Branch", lambda r: r["trainer"].branch or ""),
            ("PT sessions", lambda r: r["sessions"]),
            ("PT value", lambda r: r["pt_value"]),
            ("PT percent", lambda r: r["pt_percent"]),
            ("PT commission", lambda r: r["pt_pay"]),
            ("Classes", lambda r: r["classes"]),
            ("Class hours", lambda r: r["class_hours"]),
            ("Class percent", lambda r: r["class_percent"]),
            ("Class commission", lambda r: r["class_pay"]),
            ("Total", lambda r: r["total"]),
        ]
        params = {**self.branch_params(), "month": f"{start:%Y-%m}"}
        return services.payroll_rows(start, end, self.scope()), columns, params

    def at_risk(self):
        members = services.churn_risk_members(self.scope())
        columns = [
            ("Member code", lambda r: r["member"].member_code),
            ("Member", lambda r: r["member"].user),
            ("Phone", lambda r: r["member"].user.phone),
            ("Last visit", lambda r: r["member"].last_visit),
            ("Plan ends", lambda r: r["member"].ends_on),
            ("Why", lambda r: ", ".join(r["reasons"])),
            ("Branch", lambda r: r["member"].branch or ""),
        ]
        rows = (services.risk_row(member) for member in members)
        return rows, columns, self.branch_params()


class AnnouncementCreateView(ManagerRequiredMixin, CreateView):
    form_class = AnnouncementForm
    template_name = "administration/announcement_form.html"
    success_url = reverse_lazy("administration:announcement_create")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def current(self):
        """Announcements that run now or later, which this person may stop."""
        queryset = Announcement.objects.filter(
            is_active=True, ends_at__gte=timezone.now()
        ).select_related("branch")
        if self.request.user.role != "ADMIN":
            queryset = queryset.filter(branch=self.request.user.home_branch_id or 0)
        return queryset

    def get_context_data(self, **kwargs):
        return super().get_context_data(current=self.current(), **kwargs)

    def post(self, request, *args, **kwargs):
        stop = request.POST.get("stop")
        if stop is None:
            return super().post(request, *args, **kwargs)
        announcement = get_object_or_404(
            self.current(), pk=stop if stop.isdecimal() else 0
        )
        announcement.is_active = False
        announcement.save()
        messages.success(request, f"“{announcement.title}” is no longer shown.")
        return redirect(self.success_url)

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.starts_at > timezone.now():
            start = timezone.localtime(self.object.starts_at)
            text = f"The announcement goes out on {start:%d %b %Y at %H:%M}."
        else:
            text = "The announcement is live. Messages go out within 5 minutes."
        messages.success(self.request, text)
        return response


class EquipmentListView(StaffRequiredMixin, BranchScopedMixin, ListView):
    model = EquipmentAsset
    template_name = "administration/equipment.html"
    context_object_name = "assets"
    paginate_by = PAGE_SIZE

    def get_queryset(self):
        open_tickets = MaintenanceTicket.objects.exclude(
            status="RESOLVED"
        ).select_related("reported_by")
        queryset = (
            super()
            .get_queryset()
            .select_related("branch")
            .prefetch_related(Prefetch("tickets", open_tickets, to_attr="open_tickets"))
        )
        status = self.request.GET.get("status")
        if status in EquipmentAsset.Status.values:
            queryset = queryset.filter(status=status)
        elif status == "SERVICE_DUE":
            queryset = queryset.filter(
                next_service_due__lte=timezone.localdate()
            ).exclude(status="RETIRED")
        text = self.request.GET.get("q", "").strip()
        if text:
            queryset = queryset.filter(
                Q(name__icontains=text) | Q(serial_no__icontains=text)
            )
        return queryset

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            statuses=[*EquipmentAsset.Status.choices, ("SERVICE_DUE", "Service due")],
            **kwargs,
        )


class MaintenanceTicketCreateView(LoginRequiredMixin, CreateView):
    """Anyone with an account can report a machine at their own branch."""

    form_class = MaintenanceTicketForm
    template_name = "administration/ticket_form.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_initial(self):
        return {"asset": self.request.GET.get("asset")}

    def get_context_data(self, **kwargs):
        user = self.request.user
        context = super().get_context_data(**kwargs)
        context["has_machines"] = context["form"].fields["asset"].queryset.exists()
        context["has_branch"] = user.role == "ADMIN" or bool(
            services.user_branch_id(user)
        )
        context["my_tickets"] = user.maintenance_tickets.select_related("asset")[:10]
        return context

    def form_valid(self, form):
        ticket = services.report_equipment(form.save(commit=False), self.request.user)
        messages.success(
            self.request,
            f"Thank you. {ticket.asset.name} is marked as out of order and the "
            "branch staff know about it.",
        )
        if self.request.user.is_staff_role():
            return redirect("administration:equipment")
        return redirect("administration:ticket_create")


class TicketResolveView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        tickets = MaintenanceTicket.objects.select_related("asset")
        if request.user.role != "ADMIN":
            tickets = tickets.filter(asset__branch=request.user.home_branch_id or 0)
        ticket = get_object_or_404(tickets, pk=pk)
        if ticket.status == MaintenanceTicket.Status.RESOLVED:
            messages.info(request, "This ticket was already closed.")
            return redirect("administration:equipment")
        ticket.resolve()
        if ticket.asset.status == EquipmentAsset.Status.WORKING:
            text = f"Ticket closed. {ticket.asset.name} is working again."
        elif ticket.asset.status == EquipmentAsset.Status.RETIRED:
            text = f"Ticket closed. {ticket.asset.name} stays retired."
        else:
            text = f"Ticket closed. {ticket.asset.name} still has other open tickets."
        messages.success(request, text)
        return redirect("administration:equipment")


class StaffRosterView(StaffRequiredMixin, BranchScopedMixin, ListView):
    """One week of shifts. Managers and admins add and remove them here."""

    model = StaffShift
    template_name = "administration/roster.html"
    context_object_name = "shifts"

    def week_start(self) -> date:
        day = day_from_param(self.request.GET.get("week")) or timezone.localdate()
        return day - timedelta(days=day.weekday())

    def get_queryset(self):
        start = self.week_start()
        return (
            super()
            .get_queryset()
            .filter(date__range=(start, start + timedelta(days=6)))
            .select_related("staff", "branch")
        )

    def can_edit(self) -> bool:
        return self.request.user.role in ManagerRequiredMixin.allowed_roles

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        start = self.week_start()
        shifts = context["shifts"]
        context["days"] = [
            {
                "date": start + timedelta(days=i),
                "shifts": [s for s in shifts if s.date == start + timedelta(days=i)],
            }
            for i in range(7)
        ]
        context["previous_week"] = (start - timedelta(days=7)).isoformat()
        context["next_week"] = (start + timedelta(days=7)).isoformat()
        context["can_edit"] = self.can_edit()
        if self.can_edit() and "form" not in context:
            context["form"] = StaffShiftForm(user=self.request.user)
        return context

    def post(self, request, *args, **kwargs):
        if not self.can_edit():
            return self.handle_no_permission()
        delete = request.POST.get("delete")
        if delete is not None:
            shifts = BranchScopedMixin.get_queryset(self)
            shift = get_object_or_404(shifts, pk=delete if delete.isdecimal() else 0)
            shift.delete()
            messages.success(request, f"The shift of {shift.staff} is removed.")
            return redirect(request.get_full_path())
        form = StaffShiftForm(request.POST, user=request.user)
        if form.is_valid():
            shift = form.save()
            messages.success(request, f"The shift of {shift.staff} is saved.")
            return redirect(
                f"{reverse('administration:roster')}?week={shift.date.isoformat()}"
            )
        self.object_list = self.get_queryset()
        return self.render_to_response(self.get_context_data(form=form))


class AuditLogListView(ManagerRequiredMixin, ListView):
    """Admins see every entry, managers what the people of their branch did."""

    model = AuditLog
    template_name = "administration/audit_log.html"
    context_object_name = "entries"
    paginate_by = PAGE_SIZE

    def get_queryset(self):
        queryset = super().get_queryset().select_related("actor")
        user = self.request.user
        if user.role != "ADMIN":
            queryset = queryset.filter(actor__home_branch=user.home_branch_id or 0)
        self.filter_form = AuditFilterForm(self.request.GET)
        if self.filter_form.is_valid():
            data = self.filter_form.cleaned_data
            if data["action"]:
                queryset = queryset.filter(action=data["action"])
            if data["model_name"]:
                queryset = queryset.filter(model_name=data["model_name"])
            if data["q"]:
                queryset = queryset.filter(
                    Q(actor__email__icontains=data["q"])
                    | Q(actor__first_name__icontains=data["q"])
                    | Q(actor__last_name__icontains=data["q"])
                )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(filter_form=self.filter_form, **kwargs)
        for entry in context["entries"]:
            entry.details = services.describe_changes(entry.changes)
        return context
