from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, F, Max, OuterRef, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import CreateView, DetailView, ListView, View

from apps.billing.models import Payment
from apps.core.mixins import (
    HTMXTemplateMixin,
    MemberRequiredMixin,
    RoleRequiredMixin,
    TrainerRequiredMixin,
)

from . import services
from .forms import (
    AssignmentForm,
    CheckInReplyForm,
    CoachCheckInForm,
    MessageForm,
    SessionNoteForm,
    SessionRequestForm,
)
from .models import (
    ClientAssignment,
    CoachCheckIn,
    PTPackage,
    PTPurchase,
    PTSession,
    SessionNote,
)

BUYERS = ("MEMBER", "FRONT_DESK", "BRANCH_MANAGER", "ADMIN")
STAFF = BUYERS[1:]


class PTPackageListView(ListView):
    """Public. ?trainer=<slug> shows what one trainer offers."""

    template_name = "training/packages.html"
    context_object_name = "packages"
    paginate_by = 12

    def get_queryset(self):
        packages = PTPackage.objects.filter(is_active=True).select_related(
            "trainer__user"
        )
        mode, trainer = self.request.GET.get("mode"), self.request.GET.get("trainer")
        if mode in ("IN_PERSON", "ONLINE"):
            packages = packages.filter(mode=mode)
        if trainer:
            packages = packages.filter(Q(trainer__slug=trainer) | Q(trainer=None))
        return packages

    def get_context_data(self, **kwargs):
        from apps.trainers.models import TrainerProfile

        user = self.request.user
        slug = self.request.GET.get("trainer", "")
        context = super().get_context_data(
            mode=self.request.GET.get("mode", ""),
            chosen=TrainerProfile.objects.filter(slug=slug).select_related("user")[:1],
            is_desk=user.is_authenticated and user.role in STAFF,
            can_buy=not user.is_authenticated or user.role in BUYERS,
            **kwargs,
        )
        member = (
            user.member_profile if user.is_authenticated and user.is_member() else None
        )
        everyone = {
            mode: list(services.trainers_for(PTPackage(mode=mode), member))
            for mode in ("IN_PERSON", "ONLINE")
        }
        for package in context["packages"]:
            if package.trainer_id:
                open_for = package.trainer.is_accepting_clients
                package.choices = [package.trainer] if open_for else []
            else:
                package.choices = everyone[package.mode]
        return context


class PTPurchaseView(RoleRequiredMixin, View):
    """Creates the purchase and opens the pay page. Staff also post a member code."""

    allowed_roles = BUYERS
    http_method_names = ["post"]

    def post(self, request, pk):
        from apps.billing.services import desk_member, payment_page, settle_cash
        from apps.trainers.models import TrainerProfile

        package = get_object_or_404(PTPackage, pk=pk, is_active=True)
        trainer_id = package.trainer_id or request.POST.get("trainer", "")
        if not str(trainer_id).isdigit():
            messages.error(request, "Choose a trainer first.")
            return redirect("training:packages")
        trainer = get_object_or_404(TrainerProfile, pk=trainer_id)
        at_desk = request.user.is_staff_role()
        member = (
            desk_member(request.user, request.POST.get("member", ""))
            if at_desk
            else request.user.member_profile
        )
        in_cash = at_desk and request.POST.get("method") == "CASH"
        try:
            purchase = services.buy_package(
                member, package, trainer, method="CASH" if in_cash else "UPI"
            )
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("training:packages")
        if in_cash:
            settle_cash(purchase.payment)
        return payment_page(request, purchase.payment)


class SessionRequestView(RoleRequiredMixin, CreateView):
    """A member books for themselves, staff for members of their branch."""

    allowed_roles = BUYERS
    form_class = SessionRequestForm
    template_name = "training/session_request.html"

    @cached_property
    def purchase(self):
        user = self.request.user
        purchases = PTPurchase.objects.select_related(
            "package", "trainer__user", "payment", "member__user"
        ).filter(payment__status__in=Payment.MONEY_IN)
        if user.is_member():
            purchases = purchases.filter(member=user.member_profile)
        elif user.role != "ADMIN":
            purchases = purchases.exclude(member__branch=None).filter(
                member__branch=user.home_branch_id
            )
        return get_object_or_404(purchases, pk=self.kwargs["pk"])

    def get_success_url(self):
        if self.request.user.is_member():
            return reverse("training:sessions")
        return reverse("training:session_request", args=[self.purchase.pk])

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "purchase": self.purchase}

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            purchase=self.purchase,
            to_book=(
                services.sessions_to_book(self.purchase)
                if self.purchase.is_active()
                else 0
            ),
            **kwargs,
        )

    def form_valid(self, form):
        try:
            self.object = services.book_pt_session(
                self.purchase, form.cleaned_data["starts_at"]
            )
        except ValidationError as error:
            form.add_error("starts_at", error)
            return self.form_invalid(form)
        messages.success(
            self.request,
            f"Request sent. {self.purchase.trainer} will confirm it.",
        )
        return redirect(self.get_success_url())


class MySessionsView(RoleRequiredMixin, ListView):
    """?when=past lists finished sessions; otherwise the ones still to come."""

    allowed_roles = ("MEMBER", "TRAINER", *services.MANAGERS)
    template_name = "training/sessions.html"
    context_object_name = "sessions"
    paginate_by = 12

    @cached_property
    def past(self):
        return self.request.GET.get("when") == "past"

    def get_queryset(self):
        sessions = services.visible_sessions(self.request.user)
        # A confirmed session stays here after its time until somebody completes it.
        is_open = Q(status__in=services.BLOCKING)
        if self.past:
            return sessions.exclude(is_open).order_by("-starts_at")
        return sessions.filter(is_open).order_by("starts_at")

    def get_context_data(self, **kwargs):
        user, today = self.request.user, timezone.localdate()
        context = super().get_context_data(past=self.past, now=timezone.now(), **kwargs)
        if user.is_member():
            member = user.member_profile
            context["purchases"] = [
                (purchase, services.sessions_to_book(purchase))
                for purchase in member.pt_purchases.filter(
                    payment__status__in=Payment.MONEY_IN, expires_on__gte=today
                ).select_related("package", "trainer__user", "payment")
                if purchase.is_active()
            ]
            context["assignments"] = member.trainer_assignments.filter(
                is_active=True
            ).select_related("trainer__user", "program", "meal_plan")
        return context


class SessionActionView(RoleRequiredMixin, View):
    allowed_roles = ("MEMBER", "TRAINER", *services.MANAGERS)
    http_method_names = ["post"]

    def post(self, request, pk):
        session = get_object_or_404(services.visible_sessions(request.user), pk=pk)
        action = request.POST.get("action", "")
        link = request.POST.get("meeting_link", "").strip()
        try:
            if link:
                PTSession._meta.get_field("meeting_link").clean(link, session)
            services.change_session(session, action, request.user, link)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request, f"Session {session.get_status_display().lower()}."
            )
            if action == "complete" and request.user.is_trainer():
                return redirect("training:session_note", pk=session.pk)
        return redirect("training:sessions")


class SessionNoteView(RoleRequiredMixin, CreateView):
    """The trainer writes the notes; the member rates the same session."""

    allowed_roles = ("MEMBER", "TRAINER")
    form_class = SessionNoteForm
    template_name = "training/session_note.html"
    success_url = reverse_lazy("training:sessions")

    @cached_property
    def session(self):
        return get_object_or_404(
            services.visible_sessions(self.request.user),
            pk=self.kwargs["pk"],
            status=PTSession.Status.COMPLETED,
        )

    def get_form_kwargs(self):
        note = SessionNote.objects.filter(session=self.session).first()
        return {
            **super().get_form_kwargs(),
            "instance": note or SessionNote(session=self.session),
            "session": self.session,
            "by_member": self.request.user.is_member(),
        }

    def get_context_data(self, **kwargs):
        return super().get_context_data(session=self.session, **kwargs)

    def form_valid(self, form):
        form.instance.session = self.session
        self.object = form.save()
        messages.success(
            self.request,
            (
                "Thanks for rating the session."
                if self.request.user.is_member()
                else "Notes saved."
            ),
        )
        return redirect(f"{self.success_url}?when=past")


class ClientListView(RoleRequiredMixin, ListView):
    allowed_roles = ("TRAINER", *services.MANAGERS)
    template_name = "training/clients.html"
    context_object_name = "clients"
    paginate_by = 12

    def get_queryset(self):
        clients = services.clients_for(self.request.user)
        text = self.request.GET.get("q", "").strip()
        for word in text.split():
            clients = clients.filter(
                Q(user__first_name__icontains=word)
                | Q(user__last_name__icontains=word)
                | Q(member_code__iexact=word)
            )
        unanswered = CoachCheckIn.objects.filter(
            member=OuterRef("pk"), trainer_reply=""
        )
        if self.request.user.is_trainer():
            unanswered = unanswered.filter(trainer=self.request.user.trainer_profile)
        return clients.annotate(
            last_workout=Max("workout_sessions__started_at"),
            needs_reply=Exists(unanswered),
        ).order_by("-needs_reply", "user__first_name", "pk")

    def get_context_data(self, **kwargs):
        return super().get_context_data(q=self.request.GET.get("q", ""), **kwargs)


class ClientDetailView(RoleRequiredMixin, DetailView):
    """One client: plan, workouts, progress, nutrition and weekly check-ins."""

    allowed_roles = ("TRAINER", *services.MANAGERS)
    template_name = "training/client_detail.html"
    context_object_name = "client"

    def get_queryset(self):
        return services.clients_for(self.request.user)

    def get_context_data(self, **kwargs):
        client, user = self.object, self.request.user
        since = timezone.localdate() - timedelta(days=6)
        checkins = client.coach_checkins.select_related("trainer__user")
        assignments = client.trainer_assignments.filter(is_active=True)
        if user.is_trainer():
            checkins = checkins.filter(trainer=user.trainer_profile)
            assignments = assignments.filter(trainer=user.trainer_profile)
        measurements = list(client.measurements.all()[:6])
        return super().get_context_data(
            assignments=assignments.select_related(
                "trainer__user", "program", "meal_plan"
            ),
            injuries=client.injuries.filter(is_active=True).select_related(
                "muscle_group"
            ),
            workouts=client.workout_sessions.filter(ended_at__isnull=False)
            .annotate(
                volume=Sum(
                    F("sets__weight_kg") * F("sets__reps"),
                    filter=~Q(sets__set_type="WARM_UP"),
                )
            )
            .order_by("-started_at")[:6],
            measurements=measurements,
            photos=(
                client.progress_photos.order_by("-date", "-id")[:3]
                if user.is_trainer()
                else []
            ),
            food_days=client.food_logs.filter(date__gte=since)
            .values("date")
            .annotate(
                calories=Sum(F("food__calories") * F("quantity")),
                protein=Sum(F("food__protein_g") * F("quantity")),
            )
            .order_by("-date"),
            target=getattr(client, "nutrition_target", None),
            checkins=checkins[:6],
            sessions=services.visible_sessions(user)
            .filter(member=client)
            .order_by("-starts_at")[:6],
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        """The trainer's reply to one weekly check-in."""
        from apps.notifications.services import notify

        self.object = self.get_object()
        if not request.user.is_trainer():
            raise PermissionDenied("Only the trainer can reply.")
        pk = request.POST.get("checkin", "")
        checkin = get_object_or_404(
            CoachCheckIn,
            pk=pk if pk.isdigit() else 0,
            member=self.object,
            trainer=request.user.trainer_profile,
        )
        form = CheckInReplyForm(request.POST, instance=checkin)
        if form.is_valid():
            form.save()
            notify(
                self.object.user,
                f"{request.user} replied to your check-in",
                checkin.trainer_reply[:200],
                reverse("training:checkin"),
                "TRAINING",
            )
            messages.success(request, "Reply sent.")
        else:
            messages.error(request, "Write a reply first.")
        return redirect("training:client_detail", pk=self.object.pk)


class AssignPlanView(TrainerRequiredMixin, CreateView):
    form_class = AssignmentForm
    template_name = "components/form_page.html"

    @cached_property
    def client_profile(self):
        return get_object_or_404(
            services.clients_for(self.request.user), pk=self.kwargs["pk"]
        )

    def get_success_url(self):
        return reverse("training:client_detail", args=[self.client_profile.pk])

    def get_initial(self):
        current = ClientAssignment.objects.filter(
            trainer=self.request.user.trainer_profile,
            member=self.client_profile,
            is_active=True,
        ).first()
        if current is None:
            return {}
        return {"program": current.program_id, "meal_plan": current.meal_plan_id}

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "trainer": self.request.user.trainer_profile,
            "member": self.client_profile,
        }

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            page_title="Assign a plan",
            page_text=f"For {self.client_profile.user}.",
            submit_label="Assign",
            cancel_url=self.get_success_url(),
            **kwargs,
        )

    def form_valid(self, form):
        self.object = services.assign_plans(
            self.request.user.trainer_profile,
            self.client_profile,
            form.cleaned_data["program"],
            form.cleaned_data["meal_plan"],
        )
        messages.success(self.request, "Plan assigned.")
        return redirect(self.get_success_url())


class InboxView(RoleRequiredMixin, ListView):
    allowed_roles = ("MEMBER", "TRAINER")
    template_name = "training/inbox.html"
    context_object_name = "contacts"
    paginate_by = 12

    def get_queryset(self):
        return services.conversations_for(self.request.user)


class ConversationView(RoleRequiredMixin, HTMXTemplateMixin, CreateView):
    """pk is the other person's user id. HTMX asks for the message list again."""

    allowed_roles = ("MEMBER", "TRAINER")
    form_class = MessageForm
    template_name = "training/conversation.html"
    partial_template_name = "training/_messages.html"
    shown = 50

    @cached_property
    def other(self):
        return get_object_or_404(
            services.contacts_for(self.request.user), pk=self.kwargs["pk"]
        )

    def get(self, request, *args, **kwargs):
        # The page polls. When the newest message is already there, send nothing.
        if request.headers.get("HX-Request"):
            newest = services.conversation(request.user, self.other).last()
            if request.GET.get("last") == str(newest.pk if newest else 0):
                return HttpResponse(status=204)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        talk = services.conversation(self.request.user, self.other)
        talk.filter(recipient=self.request.user, is_read=False).update(is_read=True)
        latest = list(
            talk.select_related("sender").order_by("-created_at", "-pk")[: self.shown]
        )
        return super().get_context_data(
            other=self.other, chat=latest[::-1], shown=self.shown, **kwargs
        )

    def form_valid(self, form):
        self.object = services.send_message(
            self.request.user, self.other, form.save(commit=False)
        )
        url = reverse("training:conversation", args=[self.other.pk])
        return redirect(f"{url}#latest")


class CoachCheckInView(MemberRequiredMixin, CreateView):
    form_class = CoachCheckInForm
    template_name = "training/checkin.html"
    success_url = reverse_lazy("training:checkin")

    @cached_property
    def member(self):
        return self.request.user.member_profile

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "member": self.member}

    def get_initial(self):
        last = self.member.coach_checkins.first()
        return {"weight_kg": last.weight_kg if last else self.member.weight_kg}

    def get_context_data(self, **kwargs):
        week = services.week_start()
        trainers = services.trainers_of(self.member)
        sent = self.member.coach_checkins.filter(week_start=week).values("trainer")
        return super().get_context_data(
            has_trainer=trainers.exists(),
            is_done=trainers.exists() and not trainers.exclude(pk__in=sent).exists(),
            week=week,
            history=self.member.coach_checkins.select_related("trainer__user")[:12],
            **kwargs,
        )

    def form_valid(self, form):
        from apps.notifications.services import notify

        if not services.trainers_of(self.member).exists():
            raise Http404("You have no trainer yet.")
        form.instance.member = self.member
        form.instance.week_start = services.week_start()
        self.object = form.save()
        notify(
            self.object.trainer.user,
            "Weekly check-in",
            f"{self.member.user} sent this week's check-in.",
            reverse("training:client_detail", args=[self.member.pk]),
            "TRAINING",
        )
        messages.success(self.request, "Check-in sent to your trainer.")
        return redirect(self.success_url)
