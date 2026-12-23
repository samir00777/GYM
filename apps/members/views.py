"""Member profile and dashboard: views."""

import base64
import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import logout
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.formats import date_format
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)

from apps.core.mixins import (
    BranchScopedMixin,
    HTMXTemplateMixin,
    MemberRequiredMixin,
    StaffRequiredMixin,
)
from apps.core.utils import client_ip

from . import services
from .forms import (
    SCREENING_QUESTIONS,
    WAIVER_TEXT,
    DeleteAccountForm,
    FitnessGoalForm,
    GoalProgressForm,
    HealthDeclarationForm,
    MemberFilterForm,
    MemberNoteForm,
    MemberProfileForm,
)
from .models import MemberProfile


class MemberDashboardView(MemberRequiredMixin, TemplateView):
    template_name = "members/dashboard.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        return super().get_context_data(
            member=user.member_profile,
            greeting=f"Hi, {user.first_name}" if user.first_name else "Your dashboard",
            today_text=date_format(timezone.localdate(), "l, j F"),
            **services.build_dashboard(user.member_profile),
            **kwargs,
        )


class MemberProfileView(MemberRequiredMixin, DetailView):
    """The member's own page. A POST updates, closes or removes one of their goals."""

    template_name = "members/profile.html"
    context_object_name = "member"

    def get_object(self, queryset=None):
        return self.request.user.member_profile

    def get_context_data(self, **kwargs):
        goals = services.goals_with_progress(self.object, include_achieved=True)
        for goal in goals:
            if goal.is_manual:
                goal.form = GoalProgressForm(instance=goal, auto_id=f"goal{goal.pk}_%s")
        return super().get_context_data(
            goals=goals,
            declaration=services.current_declaration(self.object),
            celebrate=self.request.session.pop("celebrate_goal", False),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        number = request.POST.get("goal", "")
        goal = get_object_or_404(
            request.user.member_profile.goals, pk=number if number.isdigit() else 0
        )
        action = request.POST.get("action")
        if action == "remove":
            goal.delete()
            messages.success(request, "Goal removed.")
        elif action == "achieved":
            goal.achieved = True
            goal.save(update_fields=["achieved", "updated_at"])
            request.session["celebrate_goal"] = True
            messages.success(request, "Goal marked as reached.")
        elif action == "update":
            form = GoalProgressForm(request.POST, instance=goal)
            if form.is_valid():
                form.save()
                messages.success(request, "Goal updated.")
            else:
                messages.error(request, form.errors["current_value"][0])
        else:
            messages.error(request, "Choose what to do with the goal.")
        return redirect(reverse("members:profile") + "#goals")


class MemberProfileUpdateView(MemberRequiredMixin, UpdateView):
    form_class = MemberProfileForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("members:profile")
    extra_context = {
        "page_title": "Edit your training profile",
        "page_text": "Your coach, calorie targets and crowd meter use these details.",
        "submit_label": "Save profile",
        "cancel_url": reverse_lazy("members:profile"),
    }

    def get_object(self, queryset=None):
        return self.request.user.member_profile

    def form_valid(self, form):
        services.save_profile(
            form.save(commit=False),
            date_of_birth=form.cleaned_data["date_of_birth"],
            gender=form.cleaned_data["gender"],
        )
        messages.success(self.request, "Profile saved.")
        return redirect(self.success_url)


class GoalCreateView(MemberRequiredMixin, CreateView):
    form_class = FitnessGoalForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("members:dashboard")
    extra_context = {
        "page_title": "Set a goal",
        "page_text": "One number and one date. Your dashboard shows how far you are.",
        "submit_label": "Save goal",
        "cancel_url": reverse_lazy("members:dashboard"),
    }

    def get_initial(self):
        return {"start_value": self.request.user.member_profile.weight_kg}

    def form_valid(self, form):
        form.instance.member = self.request.user.member_profile
        messages.success(self.request, "Goal saved.")
        return super().form_valid(form)


class HealthDeclarationView(MemberRequiredMixin, CreateView):
    form_class = HealthDeclarationForm
    template_name = "members/health.html"
    success_url = reverse_lazy("members:dashboard")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            waiver_text=WAIVER_TEXT,
            declaration=services.current_declaration(self.request.user.member_profile),
            **kwargs,
        )

    def form_valid(self, form):
        declaration = form.instance
        declaration.member = self.request.user.member_profile
        declaration.signed_at = timezone.now()
        declaration.ip_address = client_ip(self.request)
        response = super().form_valid(form)
        if declaration.requires_doctor_clearance():
            messages.warning(
                self.request,
                "Declaration saved. See a doctor before you train, and bring the "
                "clearance note to the front desk.",
            )
        else:
            messages.success(self.request, "Health declaration signed.")
        return response


class CheckInCodeView(MemberRequiredMixin, TemplateView):
    """The changing QR code on the whole screen."""

    template_name = "members/checkin_code.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            member=self.request.user.member_profile, **kwargs
        )


class MemberQRCodeView(MemberRequiredMixin, View):
    """The code of this half minute as a picture, for browsers that cannot make it."""

    def get(self, request, *args, **kwargs):
        from apps.attendance.services import make_checkin_token

        svg = services.generate_qr_svg(make_checkin_token(request.user.member_profile))
        response = HttpResponse(svg, content_type="image/svg+xml")
        response["Cache-Control"] = "private, no-store"
        return response


class DataExportView(MemberRequiredMixin, View):
    """Everything the gym holds about the member, as a JSON file."""

    def get(self, request, *args, **kwargs):
        from apps.administration.services import log_action

        member = request.user.member_profile
        content = json.dumps(
            services.export_member_data(member),
            cls=DjangoJSONEncoder,
            ensure_ascii=False,
            indent=2,
        )
        log_action("EXPORT", "MemberProfile", member.pk)
        response = HttpResponse(content, content_type="application/json")
        response["Content-Disposition"] = (
            f'attachment; filename="my-data-{member.member_code}.json"'
        )
        response["Cache-Control"] = "private, no-store"
        return response


class DeleteAccountView(MemberRequiredMixin, FormView):
    form_class = DeleteAccountForm
    template_name = "members/delete_account.html"
    success_url = reverse_lazy("core:home")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_context_data(self, **kwargs):
        member = self.request.user.member_profile
        return super().get_context_data(
            subscription=member.active_subscription(), **kwargs
        )

    def form_valid(self, form):
        from apps.administration.services import log_action

        member = self.request.user.member_profile
        services.anonymise_member(member)
        log_action("DELETE", "MemberProfile", member.pk)
        logout(self.request)
        messages.success(self.request, "Your account is closed and your data deleted.")
        return super().form_valid(form)


class MemberListView(
    StaffRequiredMixin, BranchScopedMixin, HTMXTemplateMixin, ListView
):
    model = MemberProfile
    template_name = "members/member_list.html"
    partial_template_name = "members/_member_table.html"
    context_object_name = "members"
    paginate_by = 12

    def get_queryset(self):
        self.filter_form = MemberFilterForm(
            self.request.GET or None, user=self.request.user
        )
        members = (
            super()
            .get_queryset()
            .filter(user__is_active=True)
            .select_related("user", "branch")
        )
        return self.filter_form.filter_queryset(services.with_staff_columns(members))

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filter_form=self.filter_form,
            soon=timezone.localdate() + timedelta(days=services.ENDING_SOON_DAYS),
            **kwargs,
        )


class MemberStaffDetailView(StaffRequiredMixin, BranchScopedMixin, DetailView):
    """One member for staff. A POST adds a private note."""

    model = MemberProfile
    template_name = "members/member_detail.html"
    context_object_name = "member"

    def get_queryset(self):
        return super().get_queryset().select_related("user", "branch")

    def get_context_data(self, **kwargs):
        member = self.object
        declaration = member.health_declarations.first()
        # Health answers are private: the front desk sees only the flag.
        may_read = self.request.user.role in ("BRANCH_MANAGER", "ADMIN")
        answers = declaration.answers if declaration and may_read else {}
        return super().get_context_data(
            membership=services.membership_summary(member),
            subscriptions=member.subscriptions.select_related("plan", "branch")[:5],
            checkins=member.checkins.select_related("branch")[:5],
            goals=services.goals_with_progress(member),
            notes=member.notes.select_related("author"),
            note_form=kwargs.pop("note_form", None) or MemberNoteForm(),
            declaration=declaration,
            declaration_is_current=services.current_declaration(member) is not None,
            health_answers=[
                question
                for key, question in SCREENING_QUESTIONS.items()
                if answers.get(key) == "yes"
            ],
            health_details=answers.get("details", ""),
            medical_notes=member.medical_notes if may_read else "",
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = MemberNoteForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(note_form=form))
        form.instance.member = self.object
        form.instance.author = request.user
        form.save()
        messages.success(request, "Note added.")
        return redirect(self.object)


class MemberCardView(StaffRequiredMixin, BranchScopedMixin, DetailView):
    """A printed code for members without a phone. Staff can block it."""

    model = MemberProfile
    template_name = "members/card.html"
    context_object_name = "member"

    def get(self, request, *args, **kwargs):
        member = self.get_object()
        if not member.has_card:
            messages.error(request, "This member has no card. Make one first.")
            return redirect("members:staff_detail", pk=member.pk)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        svg = services.generate_qr_svg(self.object.qr_token)
        picture = base64.b64encode(svg.encode()).decode()
        return super().get_context_data(picture=picture, **kwargs)

    def post(self, request, *args, **kwargs):
        from apps.attendance.services import block_card, issue_card

        member = self.get_object()
        if request.POST.get("action") == "issue":
            issue_card(member)
            return redirect("members:card", pk=member.pk)
        block_card(member)
        messages.success(request, "The card is blocked.")
        return redirect("members:staff_detail", pk=member.pk)
