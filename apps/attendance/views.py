from django.contrib import messages
from django.contrib.auth import logout
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import FormView, ListView, TemplateView, View

from apps.core.mixins import (
    HTMXTemplateMixin,
    ManagerRequiredMixin,
    MemberRequiredMixin,
    RoleRequiredMixin,
    StaffRequiredMixin,
)
from apps.core.models import Branch
from apps.core.utils import address_key
from apps.trainers.models import WEEKDAYS

from . import services
from .forms import (
    KioskDeviceForm,
    KioskPairForm,
    ManualCheckInForm,
    PINCheckInForm,
    SetPINForm,
)
from .models import CheckIn

KIOSK_COOKIE, KIOSK_COOKIE_DAYS = "gainz_kiosk", 400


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
        if getattr(self.request.user, "role", "") == "ADMIN":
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


class KioskDeviceMixin(DeskMixin):
    """Opens a page for a connected tablet, which has a cookie and no user account.

    Staff who are logged in can open it too, for a test.
    """

    device = None

    def dispatch(self, request, *args, **kwargs):
        self.device = services.find_kiosk(request.COOKIES.get(KIOSK_COOKIE, ""))
        if self.device:
            # Past the check of the role: a tablet has none.
            return super(RoleRequiredMixin, self).dispatch(request, *args, **kwargs)
        if request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        url = reverse("attendance:kiosk_pair")
        if request.headers.get("HX-Request"):
            return HttpResponse(headers={"HX-Redirect": url})
        return redirect(url)

    @cached_property
    def branch(self):
        return self.device.branch if self.device else super().branch


class KioskCheckInView(KioskDeviceMixin, HTMXTemplateMixin, FormView):
    """Full screen for the tablet at the entrance: show the QR code or type the PIN."""

    form_class = PINCheckInForm
    template_name = "attendance/kiosk.html"
    partial_template_name = "attendance/_kiosk_panel.html"

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        if self.device and not request.headers.get("HX-Request"):
            # Again on each start, so a tablet in use never loses its cookie.
            set_kiosk_cookie(request, response, request.COOKIES[KIOSK_COOKIE])
        return response

    def post(self, request, *args, **kwargs):
        if "token" not in request.POST:
            return super().post(request, *args, **kwargs)
        return self.answer(
            services.check_in_token, request.POST["token"][:200], self.branch
        )

    def form_valid(self, form):
        return self.answer(
            services.check_in_member,
            form.cleaned_data["member"],
            self.branch,
            CheckIn.Method.PIN,
        )

    def answer(self, *check_in):
        result = self.try_check_in(*check_in)
        visit = result.get("visit")
        if visit and visit.member and not visit.checked_out_at:
            result["booking"] = services.booking_today(visit.member, self.branch)
        return self.render_to_response(
            self.get_context_data(form=PINCheckInForm(), **result)
        )


class KioskPingView(KioskDeviceMixin, View):
    """The kiosk asks every minute. A blocked one is sent to the code page."""

    http_method_names = ["get"]

    def get(self, request):
        return HttpResponse(status=204)


class KioskPairView(FormView):
    """Connects a tablet with the code of a manager."""

    form_class = KioskPairForm
    template_name = "attendance/kiosk_pair.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "address": address_key(self.request)}

    def form_valid(self, form):
        _, cookie = form.cleaned_data["code"]
        # Nobody may stay logged in on a tablet at the entrance.
        logout(self.request)
        response = redirect("attendance:kiosk")
        set_kiosk_cookie(self.request, response, cookie)
        return response


def set_kiosk_cookie(request, response, text: str) -> None:
    """The browser sends it to the kiosk address only, and no script can read it."""
    response.set_cookie(
        KIOSK_COOKIE,
        text,
        max_age=KIOSK_COOKIE_DAYS * 24 * 3600,
        path=reverse("attendance:kiosk"),
        secure=request.is_secure(),
        httponly=True,
        samesite="Lax",
    )


class KioskDeviceListView(ManagerRequiredMixin, FormView):
    """The tablets of a branch: add, connect and block them."""

    form_class = KioskDeviceForm
    template_name = "attendance/kiosk_devices.html"

    def get_queryset(self):
        return services.visible_kiosks(self.request.user)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_context_data(self, **kwargs):
        return super().get_context_data(devices=self.get_queryset(), **kwargs)

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action")
        if action not in ("code", "block"):
            return super().post(request, *args, **kwargs)
        pk = request.POST.get("device", "")
        device = get_object_or_404(
            self.get_queryset(), pk=pk if pk.isdecimal() and len(pk) < 16 else 0
        )
        if action == "code":
            return self.show_code(device)
        device.block()
        messages.success(request, f"{device.name} is blocked.")
        return redirect("attendance:kiosk_devices")

    def form_valid(self, form):
        user = self.request.user
        if user.role != "ADMIN":
            form.instance.branch = user.home_branch
        if form.instance.branch_id is None:
            form.add_error(None, "Your account has no branch. Ask an admin to set one.")
            return self.form_invalid(form)
        form.instance.created_by = user
        return self.show_code(form.save())

    def show_code(self, device):
        """The code is on this page only. The database keeps no copy of it."""
        response = self.render_to_response(
            self.get_context_data(
                form=KioskDeviceForm(user=self.request.user),
                code=services.create_pairing_code(device),
                code_device=device,
            )
        )
        response["Cache-Control"] = "private, no-store"
        return response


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
