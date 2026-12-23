"""Gym tours: views."""

from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import CreateView, DetailView, ListView, View

from apps.core.mixins import BranchScopedMixin, HTMXTemplateMixin, StaffRequiredMixin
from apps.core.models import Branch
from apps.core.utils import client_ip
from apps.enquiries.services import branch_from_param
from apps.enquiries.views import VisitorFormMixin

from . import services
from .forms import (
    TourBookingForm,
    TourFeedbackForm,
    TourFilterForm,
    TourManageFilterForm,
    TourSlotForm,
)
from .models import TourBooking, TourSlot, VirtualTour

DAYS_SHOWN = 7


def site_url(request) -> str:
    """The address of this site, for links in mails."""
    return request.build_absolute_uri("/").rstrip("/")


class TourSlotListView(HTMXTemplateMixin, ListView):
    """One branch, seven days: every slot, the full ones switched off."""

    template_name = "tours/slot_list.html"
    partial_template_name = "tours/_week.html"
    context_object_name = "slots"

    @cached_property
    def branch(self):
        user = self.request.user
        return (
            branch_from_param(self.request.GET.get("branch"))
            or (user.home_branch if user.is_authenticated else None)
            or Branch.objects.first()
        )

    @cached_property
    def first_day(self):
        form = TourFilterForm({"date": self.request.GET.get("date")})
        chosen = form.cleaned_data.get("date") if form.is_valid() else None
        return max(chosen or timezone.localdate(), timezone.localdate())

    def get_queryset(self):
        if self.branch is None:
            return TourSlot.objects.none()
        return services.open_slots(self.branch).filter(
            starts_at__date__gte=self.first_day,
            starts_at__date__lt=self.first_day + timedelta(days=DAYS_SHOWN),
        )

    def get_context_data(self, **kwargs):
        today = timezone.localdate()
        days = {
            self.first_day + timedelta(days=offset): [] for offset in range(DAYS_SHOWN)
        }
        for slot in self.object_list:
            days[timezone.localdate(slot.starts_at)].append(slot)
        earlier = max(today, self.first_day - timedelta(days=DAYS_SHOWN))
        next_free = None
        if not any(slot.places_left > 0 for slot in self.object_list) and self.branch:
            next_free = (
                services.open_slots(self.branch)
                .filter(places_left__gt=0, starts_at__date__gte=self.first_day)
                .first()
            )
        return super().get_context_data(
            branch=self.branch,
            days=[
                {"date": day, "slots": slots, "is_today": day == today}
                for day, slots in days.items()
            ],
            earlier=earlier if self.first_day > today else None,
            later=self.first_day + timedelta(days=DAYS_SHOWN),
            next_free=next_free,
            filter_form=TourFilterForm(
                initial={
                    "branch": self.branch.slug if self.branch else None,
                    "date": self.first_day,
                }
            ),
            **kwargs,
        )


class TourBookingCreateView(VisitorFormMixin, CreateView):
    form_class = TourBookingForm
    template_name = "tours/booking_form.html"

    @cached_property
    def slot(self) -> TourSlot:
        return get_object_or_404(
            TourSlot.objects.select_related("branch"), pk=self.kwargs["pk"]
        )

    def get(self, request, *args, **kwargs):
        if not self.slot.is_bookable():
            messages.warning(request, "This tour is full or closed. Pick another time.")
            return redirect(f"{reverse('tours:list')}?branch={self.slot.branch.slug}")
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        return {**self.person_initial(), "slot": self.slot.pk}

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["slot"].queryset = TourSlot.objects.filter(pk=self.slot.pk)
        return form

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            slot=self.slot,
            minutes=services.TOUR_MINUTES,
            is_walk_in=bool(self.staff_user),
            **kwargs,
        )

    def form_valid(self, form):
        limited = self.rate_limited(form)
        if limited:
            return limited
        data = form.cleaned_data
        origin = (
            {"source": "WALK_IN"}
            if self.staff_user
            else {
                "ip_address": client_ip(self.request),
                "utm_source": self.request.GET.get("utm_source", "")[:80],
            }
        )
        try:
            booking = services.book_tour(
                data["slot"],
                name=data["name"],
                phone=data["phone"],
                email=data["email"],
                notes=data["notes"],
                by_user=self.staff_user,
                base_url=site_url(self.request),
                **origin,
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        self.note_consent(form, "tour")
        self.request.session["booked_tour"] = booking.reference_code
        return redirect("tours:confirmation", code=booking.reference_code)


class TourConfirmationView(DetailView):
    """The booking, for whoever has the reference code. A POST cancels it."""

    template_name = "tours/confirmation.html"
    context_object_name = "booking"

    def get_object(self, queryset=None):
        return get_object_or_404(
            TourBooking.objects.select_related("slot__branch", "slot__guide"),
            reference_code=self.kwargs["code"],
        )

    def get_context_data(self, **kwargs):
        booking = self.object
        is_open = booking.status in services.OPEN_STATUSES
        return super().get_context_data(
            just_booked=self.request.session.pop("booked_tour", None)
            == booking.reference_code,
            can_cancel=is_open and booking.slot.starts_at > timezone.now(),
            can_review=booking.status == "COMPLETED"
            and not hasattr(booking, "feedback"),
            minutes=services.TOUR_MINUTES,
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        booking = self.get_object()
        if booking.slot.starts_at > timezone.now() and services.cancel_tour(booking):
            messages.success(request, "Your tour is cancelled.")
        else:
            messages.error(request, "This tour can no longer be cancelled here.")
        return redirect("tours:confirmation", code=booking.reference_code)


class TourICSView(View):
    def get(self, request, code, *args, **kwargs):
        booking = get_object_or_404(
            TourBooking.objects.select_related("slot__branch").exclude(
                status="CANCELLED"
            ),
            reference_code=code,
        )
        response = HttpResponse(
            services.build_ics(booking), content_type="text/calendar; charset=utf-8"
        )
        response["Content-Disposition"] = 'attachment; filename="gym-tour.ics"'
        return response


class VirtualTourView(ListView):
    template_name = "tours/virtual.html"
    context_object_name = "tours"
    paginate_by = 12

    def get_queryset(self):
        self.branch = branch_from_param(self.request.GET.get("branch"))
        tours = VirtualTour.objects.select_related("branch")
        return tours.filter(branch=self.branch) if self.branch else tours

    def get_context_data(self, **kwargs):
        from apps.classes.services import embed_url

        context = super().get_context_data(
            branch=self.branch,
            branches=Branch.objects.filter(virtual_tours__isnull=False).distinct(),
            **kwargs,
        )
        for tour in context["tours"]:
            tour.embed = embed_url(tour.media_url)
            tour.is_image = services.is_image_url(tour.media_url)
        return context


class TourFeedbackView(CreateView):
    """One form per visit, open once staff marked the tour as completed."""

    form_class = TourFeedbackForm
    template_name = "components/form_page.html"

    @cached_property
    def booking(self) -> TourBooking:
        return get_object_or_404(
            TourBooking.objects.select_related("slot__branch"),
            reference_code=self.kwargs["code"],
            status="COMPLETED",
        )

    def dispatch(self, request, *args, **kwargs):
        if hasattr(self.booking, "feedback"):
            messages.info(request, "We already have your feedback. Thank you.")
            return redirect("tours:confirmation", code=self.booking.reference_code)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        when = timezone.localtime(self.booking.slot.starts_at)
        return super().get_context_data(
            page_title="How was your tour?",
            page_text=f"{self.booking.slot.branch}, {when:%d %b %Y}. It takes a minute.",
            submit_label="Send feedback",
            **kwargs,
        )

    def form_valid(self, form):
        form.instance.booking = self.booking
        messages.success(self.request, "Thank you. The branch reads every answer.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("tours:confirmation", args=[self.booking.reference_code])


class TourManageView(StaffRequiredMixin, BranchScopedMixin, ListView):
    """Slots of the branch with their bookings. A POST opens or closes one slot."""

    model = TourSlot
    template_name = "tours/manage.html"
    context_object_name = "slots"
    paginate_by = 12

    def get_queryset(self):
        self.filter_form = TourManageFilterForm(self.request.GET)
        slots = self.filter_form.filter_queryset(super().get_queryset())
        # Counted apart from the filter, so a search does not change the places left.
        return (
            services.with_places(TourSlot.objects.filter(pk__in=slots.values("pk")))
            .order_by(*slots.query.order_by or ["starts_at"])
            .select_related("branch", "guide")
            .prefetch_related(
                Prefetch(
                    "bookings",
                    TourBooking.objects.select_related("feedback").order_by(
                        "created_at"
                    ),
                )
            )
        )

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filter_form=self.filter_form, now=timezone.now(), **kwargs
        )

    def post(self, request, *args, **kwargs):
        number = request.POST.get("slot", "")
        slot = get_object_or_404(
            super().get_queryset(), pk=number if number.isdigit() else 0
        )
        slot.is_active = not slot.is_active
        slot.save(update_fields=["is_active", "updated_at"])
        messages.success(
            request,
            (
                "The slot is open for booking."
                if slot.is_active
                else "The slot is closed. Existing bookings stay."
            ),
        )
        return redirect(request.get_full_path())


class TourSlotCreateView(StaffRequiredMixin, CreateView):
    form_class = TourSlotForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("tours:manage")
    extra_context = {
        "page_title": "Add a tour slot",
        "page_text": "Visitors can book it as soon as you save it.",
        "submit_label": "Add slot",
        "cancel_url": reverse_lazy("tours:manage"),
    }

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_initial(self):
        return {"branch": self.request.user.home_branch_id}

    def form_valid(self, form):
        data, made = form.cleaned_data, 0
        for starts_at in form.slot_times():
            _, created = TourSlot.objects.get_or_create(
                branch=data["branch"],
                starts_at=starts_at,
                defaults={"capacity": data["capacity"], "guide": data["guide"]},
            )
            made += created
        messages.success(
            self.request, "Slot added." if made == 1 else f"{made} slots added."
        )
        return redirect(self.success_url)


class TourStatusUpdateView(StaffRequiredMixin, View):
    """Confirmed, completed, no-show or cancelled, for one booking of the branch."""

    def post(self, request, *args, **kwargs):
        bookings = TourBooking.objects.select_related(
            "slot__branch", "enquiry", "feedback"
        )
        if request.user.role != "ADMIN":
            bookings = bookings.filter(slot__branch=request.user.home_branch_id)
        booking = get_object_or_404(bookings, pk=kwargs["pk"])
        error = ""
        try:
            services.set_status(
                booking,
                request.POST.get("status", ""),
                staff=request.user,
                base_url=site_url(request),
            )
        except ValidationError as problem:
            error = problem.messages[0]
        if request.headers.get("HX-Request"):
            return render(
                request,
                "tours/_booking.html",
                {
                    "booking": booking,
                    "slot": booking.slot,
                    "now": timezone.now(),
                    "error": error,
                },
            )
        if error:
            messages.error(request, error)
        else:
            messages.success(
                request, f"{booking.name}: {booking.get_status_display().lower()}."
            )
        return redirect("tours:manage")
