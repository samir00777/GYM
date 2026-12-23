"""Member profile and dashboard: views."""

import base64
import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import logout
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.formats import date_format
from django.utils.functional import cached_property
from django.utils.translation import get_language
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)
from django.views.generic.detail import SingleObjectMixin

from apps.accounts.forms import check_birthday
from apps.accounts.services import ASK_PASSWORD
from apps.administration.services import log_action
from apps.core.legal import (
    FREE_CHOICES,
    NEEDED,
    Purpose,
    document_html,
    has_consent,
    record_consent,
    withdraw_consent,
)
from apps.core.mixins import (
    BranchScopedMixin,
    HTMXTemplateMixin,
    MemberRequiredMixin,
    StaffRequiredMixin,
)
from apps.core.models import LegalDocument
from apps.core.utils import client_ip
from apps.notifications.services import notify

from . import services
from .forms import (
    SCREENING_QUESTIONS,
    WAIVER_TEXT,
    DeleteAccountForm,
    FitnessGoalForm,
    GoalProgressForm,
    GuardianConsentForm,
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
        if form.cleaned_data.get("health_consent"):
            record_consent(Purpose.HEALTH, source="profile", request=self.request)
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

    @cached_property
    def waiver(self):
        return LegalDocument.current("waiver", get_language())

    def get_form_kwargs(self):
        kwargs = {**super().get_form_kwargs(), "user": self.request.user}
        if self.waiver:
            kwargs["waiver_version"] = f"{self.waiver.version} {self.waiver.language}"
        return kwargs

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            waiver_text=document_html(self.waiver) if self.waiver else WAIVER_TEXT,
            declaration=services.current_declaration(self.request.user.member_profile),
            **kwargs,
        )

    def form_valid(self, form):
        declaration = form.instance
        declaration.member = self.request.user.member_profile
        declaration.signed_at = timezone.now()
        declaration.ip_address = client_ip(self.request)
        response = super().form_valid(form)
        if not has_consent(self.request.user, Purpose.HEALTH):
            record_consent(
                Purpose.HEALTH, source="health declaration", request=self.request
            )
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


class PrivacyView(MemberRequiredMixin, TemplateView):
    """My data: download, correct, take back a consent, delete, complain."""

    template_name = "members/privacy.html"
    needs_guardian = False

    def get_context_data(self, **kwargs):
        user = self.request.user
        given = {
            record.purpose: record
            for record in user.consents.filter(withdrawn_at=None).order_by("given_at")
        }
        return super().get_context_data(
            choices=[
                {
                    "value": purpose.value,
                    "label": purpose.label,
                    "record": given.get(purpose),
                }
                for purpose in FREE_CHOICES
            ],
            fixed=[given[purpose] for purpose in NEEDED if purpose in given],
            **kwargs,
        )

    def post(self, request):
        purpose = request.POST.get("purpose")
        if purpose not in FREE_CHOICES:
            messages.error(request, "Choose one of the consents.")
        elif request.POST.get("action") == "withdraw":
            withdraw_consent(purpose, user=request.user)
            if purpose == Purpose.HEALTH:
                services.forget_health(request.user.member_profile)
            messages.success(request, "Done. You can change your mind at any time.")
        elif purpose == Purpose.HEALTH:
            return redirect("members:health")  # The consent is part of that form.
        else:
            if not has_consent(request.user, purpose):
                record_consent(purpose, source="my data", request=request)
            messages.success(request, "Saved.")
        return redirect("members:privacy")


class GuardianConsentView(MemberRequiredMixin, CreateView):
    """A parent signs for a member under 18. The front desk checks it once."""

    form_class = GuardianConsentForm
    template_name = "members/guardian.html"
    success_url = reverse_lazy("members:guardian")
    needs_guardian = False

    @cached_property
    def member(self):
        return self.request.user.member_profile

    def get(self, request, *args, **kwargs):
        if not request.user.is_minor():
            return redirect("members:dashboard")
        return super().get(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "member": self.member}

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            guardian=getattr(self.member, "guardian", None), **kwargs
        )

    def form_valid(self, form):
        if hasattr(self.member, "guardian") or not self.request.user.is_minor():
            return redirect(self.success_url)
        form.instance.member = self.member
        form.instance.ip_address = client_ip(self.request)
        return super().form_valid(form)


class DataExportView(MemberRequiredMixin, View):
    """Everything the gym holds about the member, as a JSON file."""

    needs_guardian = False

    def get(self, request, *args, **kwargs):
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
    needs_guardian = False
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
        # Health answers are private: the front desk sees only the flag. After 30 quiet
        # minutes a manager types the password first, and each look is in the audit log.
        is_manager = self.request.user.role in ("BRANCH_MANAGER", "ADMIN")
        asks = bool(self.request.session.get(ASK_PASSWORD))
        may_read = is_manager and not asks
        answers = declaration.answers if declaration and may_read else {}
        if may_read and (declaration or member.medical_notes):
            log_action("VIEW", "HealthDeclaration", member.pk)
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
            health_hidden=is_manager and asks,
            has_paper_declaration=services.has_paper_declaration(member),
            guardian=getattr(member, "guardian", None),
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


def parse_day(text: str):
    """The date somebody typed, or None."""
    try:
        return parse_date(text)
    except ValueError:
        return None


class MemberPapersView(StaffRequiredMixin, BranchScopedMixin, SingleObjectMixin, View):
    """What the front desk checks on paper: a parent, or the health declaration."""

    model = MemberProfile
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        member = self.get_object()
        action = request.POST.get("action")
        guardian = getattr(member, "guardian", None)
        if action == "paper":
            member.paper_declaration_on = timezone.localdate()
            member.save(update_fields=["paper_declaration_on", "updated_at"])
            text = "The declaration on paper is noted."
        elif action == "confirm" and guardian and not guardian.is_confirmed():
            guardian.confirmed_at, guardian.confirmed_by = timezone.now(), request.user
            guardian.save()
            notify(
                member.user,
                "You can train now",
                f"We checked the agreement of {guardian.name}.",
                reverse("members:dashboard"),
                "MEMBERSHIP",
            )
            text = f"{guardian.name} is confirmed. {member.user} can train now."
        elif action == "refuse" and guardian:
            guardian.delete()
            text = "The form is removed. A parent has to fill it in again."
        elif action == "birthday":
            born = parse_day(request.POST.get("date_of_birth", ""))
            try:
                if born is None:
                    raise ValidationError("Enter the date of birth.")
                member.user.date_of_birth = check_birthday(born)
            except ValidationError as error:
                messages.error(request, error.message)
                return redirect("members:staff_detail", pk=member.pk)
            member.user.save(update_fields=["date_of_birth"])
            text = "The date of birth is corrected."
        else:
            messages.error(request, "There is nothing to confirm.")
            return redirect("members:staff_detail", pk=member.pk)
        log_action("UPDATE", "MemberProfile", member.pk, {"papers": action})
        messages.success(request, text)
        return redirect("members:staff_detail", pk=member.pk)
