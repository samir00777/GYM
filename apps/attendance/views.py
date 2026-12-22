from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import FormView, ListView, TemplateView, View

from apps.core.mixins import (
    HTMXTemplateMixin,
    MemberRequiredMixin,
    StaffRequiredMixin,
)
from apps.core.models import Branch
from apps.trainers.models import WEEKDAYS

from . import services
from .forms import ManualCheckInForm, PINCheckInForm, SetPINForm
from .models import CheckIn


class DeskMixin(StaffRequiredMixin):
    """The branch at which this screen checks people in.

    Staff work at their home branch. Admins may choose one with ?branch=<id>.
    """

    @cached_property
    def branch(self):
        user = self.request.user
        if user.role != "ADMIN":
            return user.home_branch
        pk = self.request.GET.get("branch", "")
        chosen = Branch.objects.filter(pk=pk).first() if pk.isdigit() else None
        return chosen or user.home_branch or Branch.objects.first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(branch=self.branch, **kwargs)
        if self.request.user.role == "ADMIN":
            context["branches"] = Branch.objects.all()
        if self.branch:
            context["occupancy"] = services.current_occupancy(self.branch)
        return context

    def try_check_in(self, check_in, *args):
        """Context for the result card: the visit, or the reason it was refused."""
        if self.branch is None:
            return {"error": "Your account has no branch. Ask an admin to set one."}
        try:
            visit = check_in(*args)
        except ValidationError as error:
            return {"error": error.message}
        context = {"visit": visit}
        if visit.member:
            context["subscription"] = visit.member.active_subscription()
        return context


class QRScanView(DeskMixin, TemplateView):
    template_name = "attendance/scan.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(form=ManualCheckInForm(), **kwargs)


class QRCheckInView(DeskMixin, View):
    """Receives the scanned token and answers with a result card for HTMX."""

    http_method_names = ["post"]

    def post(self, request):
        token = request.POST.get("token", "")
        context = self.try_check_in(services.check_in_token, token, self.branch)
        if self.branch:
            context["occupancy"] = services.current_occupancy(self.branch)
        return render(request, "attendance/_result_card.html", context)


class KioskCheckInView(DeskMixin, HTMXTemplateMixin, FormView):
    """Full-screen PIN pad for the tablet at the entrance. Staff open it once."""

    form_class = PINCheckInForm
    template_name = "attendance/kiosk.html"
    partial_template_name = "attendance/_kiosk_panel.html"

    def form_valid(self, form):
        result = self.try_check_in(
            services.check_in_member,
            form.cleaned_data["member"],
            self.branch,
            CheckIn.Method.PIN,
        )
        return self.render_to_response(
            self.get_context_data(form=PINCheckInForm(), **result)
        )


class ManualCheckInView(DeskMixin, FormView):
    form_class = ManualCheckInForm
    template_name = "attendance/manual.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.branch:
            context["inside"] = (
                self.branch.checkins.filter(checked_out_at__isnull=True)
                .select_related("member__user", "trial_pass__enquiry")
                .order_by("-checked_in_at")
            )
        return context

    def form_valid(self, form):
        result = self.try_check_in(
            services.check_in_code, form.cleaned_data["member_code"], self.branch
        )
        return self.render_to_response(
            self.get_context_data(form=ManualCheckInForm(), **result)
        )


class CrowdMeterView(HTMXTemplateMixin, TemplateView):
    """Public: how full a branch is now and when it is usually quiet."""

    template_name = "attendance/crowd.html"
    partial_template_name = "attendance/_crowd_now.html"

    @cached_property
    def branch(self):
        user, pk = self.request.user, self.request.GET.get("branch", "")
        if pk.isdigit():
            branch = Branch.objects.filter(pk=pk).first()
            if branch is None:
                raise Http404("There is no such branch.")
            return branch
        own = None
        if user.is_authenticated:
            own = user.member_profile.branch if user.is_member() else user.home_branch
        return own or Branch.objects.first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            branch=self.branch, branches=Branch.objects.all(), **kwargs
        )
        if self.branch is None:
            return context
        context["occupancy"] = services.current_occupancy(self.branch)
        if self.request.headers.get("HX-Request"):
            return context
        today = timezone.localdate().weekday()
        day = self.request.GET.get("day", "")
        weekday = int(day) if day in ("0", "1", "2", "3", "4", "5", "6") else today
        forecast = services.busy_hours_forecast(self.branch, weekday)
        best = services.best_hours(forecast)
        busiest = max((row["average"] for row in forecast), default=0)
        inside = services.inside_today(self.branch) if weekday == today else {}
        context.update(
            weekdays=WEEKDAYS,
            weekday=weekday,
            weekday_name=WEEKDAYS[weekday][1],
            has_data=busiest > 0,
            hours=[
                {
                    **row,
                    "label": hour_label(row["hour"]),
                    "percent": round(row["average"] * 100 / busiest) if busiest else 0,
                    "is_best": row["hour"] in best,
                    "today": inside.get(row["hour"]),
                }
                for row in forecast
            ],
            best=[hour_label(hour) for hour in best],
        )
        return context


class MyAttendanceView(MemberRequiredMixin, ListView):
    """The member's visits, streak, QR code and kiosk PIN."""

    template_name = "attendance/my_attendance.html"
    context_object_name = "visits"
    paginate_by = 12

    @cached_property
    def member(self):
        return self.request.user.member_profile

    def get_queryset(self):
        return self.member.checkins.select_related("branch")

    def get_context_data(self, **kwargs):
        month = timezone.localdate().replace(day=1)
        kwargs.setdefault("pin_form", SetPINForm())
        return super().get_context_data(
            member=self.member,
            streak=services.attendance_streak(self.member),
            this_month=sum(services.visits_by_day(self.member, month).values()),
            total=self.member.checkins.count(),
            weeks=services.attendance_calendar(self.member),
            has_pin=hasattr(self.member, "access_pin"),
            **kwargs,
        )

    def post(self, request):
        form = SetPINForm(request.POST)
        if form.is_valid():
            services.set_pin(self.member, form.cleaned_data["pin"])
            messages.success(request, "Your PIN is saved.")
            return redirect("attendance:my_attendance")
        self.object_list = self.get_queryset()
        return self.render_to_response(self.get_context_data(pin_form=form))


def hour_label(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"
