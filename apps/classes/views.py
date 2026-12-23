from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import DetailView, FormView, ListView, View

from apps.core.mixins import HTMXTemplateMixin, MemberRequiredMixin, RoleRequiredMixin
from apps.core.models import Branch
from apps.core.utils import day_from_param

from . import services
from .forms import BookingForm, ClassFilterForm, FacilityBookingForm, VideoFilterForm
from .models import (
    ClassBooking,
    ClassSession,
    FacilityBooking,
    FacilitySlot,
    OnDemandVideo,
    WaitlistEntry,
)

STAFF = ("FRONT_DESK", "BRANCH_MANAGER", "ADMIN")
FACILITY_DAYS = 7


def home_branch(user):
    """The branch to show first: the user's own, or the first one of the gym."""
    branch = None
    if user.is_authenticated:
        if user.is_member():
            branch = user.member_profile.branch
        elif user.is_trainer():
            branch = user.trainer_profile.branch
        branch = branch or user.home_branch
    return branch or Branch.objects.first()


def sessions_run_by(user):
    """Classes whose roster this user may open."""
    sessions = ClassSession.objects.select_related(
        "class_type", "studio__branch", "trainer__user"
    )
    if user.role == "TRAINER":
        return sessions.filter(trainer=user.trainer_profile)
    if user.role == "ADMIN":
        return sessions
    if user.role in STAFF and user.home_branch_id:
        return sessions.filter(studio__branch=user.home_branch_id)
    return sessions.none()


def start_time(session):
    return timezone.localtime(session.starts_at).time()


class ClassScheduleView(HTMXTemplateMixin, ListView):
    """Public week timetable of one branch."""

    template_name = "classes/schedule.html"
    partial_template_name = "classes/_week.html"
    context_object_name = "sessions"

    @cached_property
    def week(self):
        day = day_from_param(self.request.GET.get("week"))
        return services.week_bounds(day or timezone.localdate())

    @cached_property
    def filter_form(self):
        data = self.request.GET.copy()
        if not data.get("branch", "").isdigit():
            branch = home_branch(self.request.user)
            data["branch"] = branch.pk if branch else ""
        return ClassFilterForm(data)

    def get_queryset(self):
        start, end = self.week
        sessions = (
            ClassSession.objects.filter(starts_at__gte=start, starts_at__lt=end)
            .select_related("class_type", "studio__branch", "trainer__user")
            .annotate(
                taken=Count("bookings", filter=~Q(bookings__status="CANCELLED")),
            )
            .order_by("starts_at")
        )
        return self.filter_form.filter_queryset(sessions)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user, now = self.request.user, timezone.now()
        booked, waiting, runs = set(), set(), set()
        shown = [session.pk for session in context["sessions"]]
        if user.is_authenticated and user.is_member():
            member = user.member_profile
            booked = set(
                member.class_bookings.exclude(status="CANCELLED")
                .filter(session__in=shown)
                .values_list("session_id", flat=True)
            )
            waiting = set(
                member.waitlist_entries.filter(session__in=shown).values_list(
                    "session_id", flat=True
                )
            )
        elif user.is_authenticated:
            runs = set(
                sessions_run_by(user).filter(pk__in=shown).values_list("pk", flat=True)
            )
        first = timezone.localdate(self.week[0])
        days = [
            {"date": first + timedelta(days=offset), "slots": []} for offset in range(7)
        ]
        # The same start time stands in the same row on every day. Row 1 holds the day names.
        times = sorted({start_time(session) for session in context["sessions"]})
        rows = {time: row for row, time in enumerate(times, start=2)}
        for session in context["sessions"]:
            session.free = max(0, session.capacity - session.taken)
            session.minutes = round(
                (session.ends_at - session.starts_at).total_seconds() / 60
            )
            session.is_booked = session.pk in booked
            session.is_waiting = session.pk in waiting
            session.has_roster = session.pk in runs
            session.is_past = session.starts_at <= now
            day = timezone.localdate(session.starts_at)
            row, slots = rows[start_time(session)], days[(day - first).days]["slots"]
            if not slots or slots[-1]["row"] != row:
                slots.append({"row": row, "sessions": []})
            slots[-1]["sessions"].append(session)
        context.update(
            days=days,
            times=times,
            today=timezone.localdate(),
            filter_form=self.filter_form,
            previous=(first - timedelta(days=7)).isoformat(),
            following=(first + timedelta(days=7)).isoformat(),
        )
        return context


class ClassSessionDetailView(DetailView):
    """Public page of one class. Members book a spot here."""

    template_name = "classes/session_detail.html"
    context_object_name = "session"

    def get_queryset(self):
        return ClassSession.objects.select_related(
            "class_type", "studio__branch", "trainer__user"
        )

    def get_context_data(self, **kwargs):
        session, user = self.object, self.request.user
        taken = services.taken_spots(session)
        context = {
            "free": session.spots_left(),
            "waiting": session.waitlist.count(),
            "cancel_until": session.starts_at
            - timedelta(hours=settings.CLASS_FREE_CANCEL_HOURS),
            "is_past": session.starts_at <= timezone.now(),
            "spot_rows": [
                [{"label": label, "taken": label in taken} for label in row]
                for row in session.studio.layout or []
            ],
        }
        if user.is_authenticated and user.is_member():
            member = user.member_profile
            booking = (
                session.bookings.filter(member=member)
                .exclude(status=ClassBooking.Status.CANCELLED)
                .first()
            )
            context |= {
                "booking": booking,
                "entry": services.with_place(
                    WaitlistEntry.objects.filter(session=session, member=member)
                ).first(),
            }
            if booking is None:
                try:
                    context["pays"] = services.check_class_booking(session, member)
                except ValidationError as error:
                    context["refusal"] = error.message
        elif user.is_authenticated:
            context["has_roster"] = sessions_run_by(user).filter(pk=session.pk).exists()
        return super().get_context_data(**(context | kwargs))


class BookClassView(MemberRequiredMixin, FormView):
    """Books the class or joins its waitlist. leave_waitlist gives the place up."""

    form_class = BookingForm

    @cached_property
    def session(self):
        return get_object_or_404(
            ClassSession.objects.select_related("studio__branch", "class_type"),
            pk=self.kwargs["pk"],
        )

    def get_success_url(self):
        return reverse("classes:session_detail", args=[self.session.pk])

    def get(self, request, *args, **kwargs):
        return redirect(self.get_success_url())

    def post(self, request, *args, **kwargs):
        if "leave_waitlist" in request.POST:
            self.session.waitlist.filter(member=request.user.member_profile).delete()
            messages.success(request, "You left the waitlist.")
            return redirect(self.get_success_url())
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "session": self.session}

    def form_valid(self, form):
        try:
            result = services.book_class(
                self.session,
                self.request.user.member_profile,
                form.cleaned_data["spot_label"],
            )
        except ValidationError as error:
            messages.error(self.request, error.message)
        else:
            if isinstance(result, WaitlistEntry):
                messages.success(
                    self.request,
                    "The class is full. You are on the waitlist and we will tell you "
                    "when a spot opens.",
                )
            else:
                messages.success(self.request, "Class booked.")
        return redirect(self.get_success_url())

    def form_invalid(self, form):
        for errors in form.errors.values():
            messages.error(self.request, errors[0])
        return redirect(self.get_success_url())


class CancelBookingView(RoleRequiredMixin, View):
    """Members cancel their own booking, staff one of their branch."""

    allowed_roles = ("MEMBER", *STAFF)
    http_method_names = ["post"]

    def post(self, request, pk):
        bookings = ClassBooking.objects.select_related("session__class_type")
        is_member = request.user.is_member()
        if is_member:
            bookings = bookings.filter(member=request.user.member_profile)
        else:
            bookings = bookings.filter(session__in=sessions_run_by(request.user))
        booking = get_object_or_404(bookings, pk=pk)
        try:
            services.cancel_booking(booking)
        except ValidationError as error:
            messages.error(request, error.message)
        else:
            booking.refresh_from_db()
            messages.success(request, self.result(booking))
        if is_member:
            return redirect("classes:my_bookings")
        return redirect("classes:roster", pk=booking.session_id)

    @staticmethod
    def result(booking):
        if not booking.is_late_cancel:
            return "Booking cancelled."
        if booking.used_credit:
            return "Booking cancelled. It was late, so the credit is used up."
        return "Booking cancelled. It was late, so it counts as a strike."


class MyBookingsView(MemberRequiredMixin, ListView):
    template_name = "classes/my_bookings.html"
    context_object_name = "bookings"
    paginate_by = 12

    @cached_property
    def past(self):
        return self.request.GET.get("when") == "past"

    def get_queryset(self):
        bookings = self.request.user.member_profile.class_bookings.select_related(
            "session__class_type", "session__studio__branch", "session__trainer__user"
        )
        is_open = Q(status="BOOKED", session__ends_at__gt=timezone.now())
        if self.past:
            return bookings.exclude(is_open).order_by("-session__starts_at")
        return bookings.filter(is_open).order_by("session__starts_at")

    def get_context_data(self, **kwargs):
        member, now = self.request.user.member_profile, timezone.now()
        wallet = getattr(member, "credit_wallet", None)
        strikes = services.recent_strikes(member)
        return super().get_context_data(
            past=self.past,
            now=now,
            waitlist=services.with_place(
                member.waitlist_entries.filter(session__starts_at__gt=now)
            )
            .select_related("session__class_type", "session__studio__branch")
            .order_by("session__starts_at"),
            facilities=member.facility_bookings.filter(
                status="BOOKED", slot__starts_at__gt=now
            )
            .select_related("slot__branch")
            .order_by("slot__starts_at"),
            credits=wallet.available() if wallet else 0,
            wallet=wallet,
            strikes=strikes.count(),
            strike_limit=services.STRIKE_LIMIT,
            blocked_until=services.blocked_until(member),
            **kwargs,
        )


class OnDemandListView(ListView):
    template_name = "classes/videos.html"
    context_object_name = "videos"
    paginate_by = 12

    @cached_property
    def filter_form(self):
        return VideoFilterForm(self.request.GET)

    def get_queryset(self):
        videos = OnDemandVideo.objects.select_related("class_type", "trainer__user")
        self.filter_form.is_valid()
        data = self.filter_form.cleaned_data
        if data.get("class_type"):
            videos = videos.filter(class_type=data["class_type"])
        if data.get("level"):
            videos = videos.filter(level=data["level"])
        if data.get("length"):
            videos = videos.filter(duration_minutes__lte=int(data["length"]))
        if data.get("no_equipment"):
            videos = videos.filter(equipment="")
        return videos

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter_form=self.filter_form, **kwargs)


class OnDemandDetailView(DetailView):
    """Free videos are public; the others need a running membership."""

    template_name = "classes/video_detail.html"
    context_object_name = "video"

    def get_queryset(self):
        return OnDemandVideo.objects.select_related("class_type", "trainer__user")

    def can_watch(self):
        user = self.request.user
        if not self.object.is_premium:
            return True
        if not user.is_authenticated:
            return False
        return not user.is_member() or user.member_profile.has_active_membership()

    def get_context_data(self, **kwargs):
        can_watch = self.can_watch()
        return super().get_context_data(
            can_watch=can_watch,
            embed=services.embed_url(self.object.video_url) if can_watch else "",
            more=self.get_queryset()
            .filter(class_type=self.object.class_type)
            .exclude(pk=self.object.pk)[:3],
            **kwargs,
        )


class FacilityBookingView(RoleRequiredMixin, FormView):
    """Slots of the coming week at one branch. cancel=<id> gives a booking back.

    Staff add ?member=GF-000123 to book for a member of their branch.
    """

    allowed_roles = ("MEMBER", *STAFF)
    form_class = FacilityBookingForm
    template_name = "classes/facilities.html"

    @cached_property
    def at_desk(self):
        return self.request.user.is_staff_role()

    @cached_property
    def member(self):
        from apps.billing.services import desk_member

        if self.at_desk:
            return desk_member(self.request.user, self.request.GET.get("member", ""))
        return self.request.user.member_profile

    def get(self, request, *args, **kwargs):
        if self.at_desk and not request.GET.get("member"):
            return render(
                request,
                "billing/desk_member.html",
                {"page_title": "Book recovery for a member", "submit": "Show slots"},
            )
        return super().get(request, *args, **kwargs)

    def get_success_url(self):
        return self.request.get_full_path()

    @cached_property
    def branch(self):
        pk = self.request.GET.get("branch", "")
        chosen = Branch.objects.filter(pk=pk).first() if pk.isdigit() else None
        return chosen or self.member.branch or home_branch(self.request.user)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "member": self.member}

    def get_context_data(self, **kwargs):
        from apps.billing.services import membership_for

        now = timezone.now()
        slots = (
            FacilitySlot.objects.filter(
                branch=self.branch,
                starts_at__gt=now,
                starts_at__lt=now + timedelta(days=FACILITY_DAYS),
            )
            .annotate(taken=Count("bookings", filter=Q(bookings__status="BOOKED")))
            .order_by("starts_at", "facility_type")
        )
        mine = self.member.facility_bookings.filter(
            status="BOOKED", slot__starts_at__gt=now
        ).select_related("slot__branch")
        my_slots = {booking.slot_id for booking in mine}
        days = {}
        for slot in slots:
            slot.free = max(0, slot.capacity - slot.taken)
            slot.is_mine = slot.pk in my_slots
            groups = days.setdefault(timezone.localdate(slot.starts_at), {})
            groups.setdefault(slot.get_facility_type_display(), []).append(slot)
        refusal = ""
        if self.branch:
            try:
                membership_for(self.member, self.branch)
            except ValidationError as error:
                refusal = error.message
        return super().get_context_data(
            branch=self.branch,
            branches=Branch.objects.all(),
            days=[(day, list(groups.items())) for day, groups in days.items()],
            mine=mine.order_by("slot__starts_at"),
            refusal=refusal,
            member=self.member,
            at_desk=self.at_desk,
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        pk = request.POST.get("cancel", "")
        if not pk:
            return super().post(request, *args, **kwargs)
        booking = get_object_or_404(
            FacilityBooking.objects.select_related("slot"),
            pk=pk if pk.isdigit() else 0,
            member=self.member,
            status="BOOKED",
        )
        try:
            services.cancel_facility_booking(booking)
        except ValidationError as error:
            messages.error(request, error.message)
        else:
            messages.success(request, "Slot cancelled.")
        return redirect(self.get_success_url())

    def form_valid(self, form):
        try:
            booking = services.book_facility(form.cleaned_data["slot"], self.member)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, f"Booked: {booking.slot}.")
        return super().form_valid(form)


class ClassRosterView(RoleRequiredMixin, DetailView):
    """Who is coming. Trainers mark attendance; staff also add members or cancel it."""

    allowed_roles = ("TRAINER", *STAFF)
    template_name = "classes/roster.html"
    context_object_name = "session"

    def get_queryset(self):
        return sessions_run_by(self.request.user)

    def get_context_data(self, **kwargs):
        session = self.object
        return super().get_context_data(
            bookings=session.bookings.exclude(status="CANCELLED")
            .select_related("member__user")
            .order_by("spot_label", "member__user__first_name"),
            waitlist=session.waitlist.select_related("member__user"),
            has_started=session.starts_at <= timezone.now(),
            is_staff_user=self.request.user.is_staff_role(),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        self.object = session = self.get_object()
        action = request.POST.get("action", "attendance")
        try:
            if action == "attendance":
                present = {
                    int(pk) for pk in request.POST.getlist("present") if pk.isdigit()
                }
                count = services.save_attendance(session, present)
                messages.success(request, f"Attendance saved: {count} came.")
            elif action in ("add", "cancel_class") and request.user.is_staff_role():
                self.staff_action(action)
            else:
                raise Http404("There is no such action.")
        except ValidationError as error:
            messages.error(request, error.message)
        return redirect("classes:roster", pk=session.pk)

    def staff_action(self, action):
        from apps.billing.services import desk_member

        if action == "cancel_class":
            told = services.cancel_session(self.object)
            messages.success(
                self.request, f"Class cancelled. {told} bookings were cancelled too."
            )
            return
        member = desk_member(self.request.user, self.request.POST.get("member", ""))
        result = services.book_class(self.object, member)
        where = "on the waitlist" if isinstance(result, WaitlistEntry) else "booked"
        messages.success(self.request, f"{member.user} is {where}.")
