"""Membership enquiries and trial passes: views."""

import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    View,
)

from apps.core.legal import record_visitor
from apps.core.mixins import StaffRequiredMixin
from apps.core.utils import address_key, client_ip

from . import services
from .forms import (
    AssignForm,
    EnquiryForm,
    FollowUpForm,
    LeadFilterForm,
    TrialPassForm,
)
from .models import Enquiry, FollowUp, TrialPass

CARDS_PER_COLUMN = 25
RATE_LIMIT_TEXT = "We already have several requests from you. Try again later, or talk to us directly."


class VisitorFormMixin:
    """Shared by the public forms: who may send them, first values and the rate limit.

    Visitors and members fill them in for themselves, staff for a walk-in.
    """

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_trainer():
            raise PermissionDenied(
                "Trainers cannot send this form. Ask the front desk."
            )
        return super().dispatch(request, *args, **kwargs)

    @property
    def staff_user(self):
        user = self.request.user
        return user if user.is_authenticated and user.is_staff_role() else None

    def person_initial(self) -> dict:
        """The logged-in member's details and the branch from the link or profile."""
        user = self.request.user
        branch = services.branch_from_param(self.request.GET.get("branch"))
        if not user.is_authenticated:
            return {"branch": branch}
        initial = {"branch": branch or user.home_branch}
        if not self.staff_user:
            initial.update(
                name=user.get_full_name(), phone=user.phone, email=user.email
            )
        return initial

    limited = False

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "is_staff": bool(self.staff_user)}

    def note_consent(self, form, source: str) -> None:
        """The visitor sent the form next to the privacy notice."""
        if not self.staff_user:
            data = form.cleaned_data
            record_visitor(
                self.request, data["email"], offers=data["offers"], source=source
            )

    def rate_limited(self, form):
        """The form again with status 429, or None when the visitor may go on."""
        if self.staff_user:
            return None
        address, phone = address_key(self.request), form.cleaned_data["phone"]
        if not services.is_rate_limited(address, phone):
            services.count_request(address, phone)
            return None
        self.limited = True  # The page then shows the phone number and WhatsApp.
        form.add_error(None, RATE_LIMIT_TEXT)
        response = self.form_invalid(form)
        response.status_code = 429
        return response


class EnquiryCreateView(VisitorFormMixin, CreateView):
    form_class = EnquiryForm
    template_name = "enquiries/enquiry_form.html"
    success_url = reverse_lazy("enquiries:thanks")

    def get_initial(self):
        params = self.request.GET
        initial = self.person_initial()
        source = params.get("source", params.get("utm_source", "")).upper()
        if source in Enquiry.Source.values:
            initial["source"] = source
        if params.get("interest") in Enquiry.Interest.values:
            initial["interest"] = params["interest"]
        return initial

    def get_context_data(self, **kwargs):
        return super().get_context_data(is_walk_in=bool(self.staff_user), **kwargs)

    def form_valid(self, form):
        limited = self.rate_limited(form)
        if limited:
            return limited
        enquiry = form.save(commit=False)
        enquiry.utm_source = self.request.GET.get("utm_source", "")[:80]
        if not self.staff_user:
            enquiry.ip_address = client_ip(self.request)
        services.register_enquiry(enquiry, by_user=self.staff_user)
        self.note_consent(form, "enquiry")
        if self.staff_user:
            messages.success(self.request, f"{enquiry.name} is in the lead list.")
            return redirect("enquiries:pipeline")
        services.thank_visitor(enquiry)
        self.request.session["enquiry_thanks"] = {"enquiry": enquiry.pk}
        return redirect(self.success_url)


class EnquiryThanksView(TemplateView):
    """Shows what this visitor just sent; the details come from their own session."""

    template_name = "enquiries/thanks.html"

    def get_context_data(self, **kwargs):
        sent = self.request.session.get("enquiry_thanks", {})
        trial = (
            TrialPass.objects.select_related("branch", "enquiry")
            .filter(pk=sent.get("trial"))
            .first()
        )
        enquiry = (
            Enquiry.objects.select_related("branch").filter(pk=sent.get("enquiry"))
        ).first()
        return super().get_context_data(
            trial=trial, enquiry=enquiry, sent=sent, **kwargs
        )


class TrialPassRequestView(VisitorFormMixin, FormView):
    form_class = TrialPassForm
    template_name = "enquiries/trial_form.html"
    success_url = reverse_lazy("enquiries:thanks")

    def get_initial(self):
        return self.person_initial()

    def form_valid(self, form):
        limited = self.rate_limited(form)
        if limited:
            return limited
        data = {
            name: form.cleaned_data[name]
            for name in ("name", "phone", "email", "branch", "valid_on")
        }
        if self.staff_user:
            data["source"] = Enquiry.Source.WALK_IN
        else:
            data["ip_address"] = client_ip(self.request)
            data["utm_source"] = self.request.GET.get("utm_source", "")[:80]
        try:
            trial = services.request_trial_pass(by_user=self.staff_user, **data)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        self.note_consent(form, "trial pass")
        # What was typed, not the older enquiry the pass may be tied to.
        self.request.session["enquiry_thanks"] = {
            "trial": trial.pk,
            "name": data["name"],
            "email": data["email"],
        }
        return super().form_valid(form)


class LeadPipelineView(StaffRequiredMixin, ListView):
    """The lead board. With ?status= it becomes a list of that step, in pages."""

    template_name = "enquiries/pipeline.html"
    context_object_name = "leads"

    def get_paginate_by(self, queryset):
        return 12 if self.request.GET.get("status") else None

    def get_queryset(self):
        self.filter_form = LeadFilterForm(self.request.GET, user=self.request.user)
        return services.with_next_follow_up(
            self.filter_form.filter_queryset(services.visible_leads(self.request.user))
        )

    def get_context_data(self, **kwargs):
        is_board = not self.request.GET.get("status")
        leads = self.object_list
        columns = []
        if is_board:
            totals = {
                row["status"]: row["total"]
                for row in leads.order_by().values("status").annotate(total=Count("pk"))
            }
            columns = [
                {
                    "status": status,
                    "label": label,
                    "leads": list(leads.filter(status=status)[:CARDS_PER_COLUMN]),
                    "total": totals.get(status, 0),
                }
                for status, label in Enquiry.Status.choices
            ]
            for column in columns:
                column["hidden"] = column["total"] - len(column["leads"])
            # The board shows its own columns; do not load the whole list as well.
            self.object_list = leads.none()
        return super().get_context_data(
            filter_form=self.filter_form,
            is_board=is_board,
            columns=columns,
            statuses=Enquiry.Status.choices,
            funnel=services.funnel_steps(leads) if is_board else [],
            total=sum(column["total"] for column in columns),
            now=timezone.now(),
            **kwargs,
        )


class LeadDetailView(StaffRequiredMixin, DetailView):
    """One lead with its history. A manager's POST hands it to someone else."""

    template_name = "enquiries/lead_detail.html"
    context_object_name = "lead"

    def get_queryset(self):
        return services.visible_leads(self.request.user)

    def get_context_data(self, **kwargs):
        lead = self.object
        kwargs.setdefault("follow_up_form", FollowUpForm())
        return super().get_context_data(
            follow_ups=lead.follow_ups.select_related("staff"),
            trial=TrialPass.objects.filter(enquiry=lead)
            .select_related("branch")
            .first(),
            tours=lead.tour_bookings.select_related("slot__branch"),
            statuses=Enquiry.Status.choices,
            assign_form=(
                AssignForm(
                    staff=services.assignable_staff(lead.branch),
                    initial={"assigned_to": lead.assigned_to_id},
                )
                if self.can_assign()
                else None
            ),
            **kwargs,
        )

    def can_assign(self) -> bool:
        return self.request.user.role in ("BRANCH_MANAGER", "ADMIN")

    def post(self, request, *args, **kwargs):
        lead = self.get_object()
        if not self.can_assign():
            raise PermissionDenied("Only a manager can hand over a lead.")
        form = AssignForm(request.POST, staff=services.assignable_staff(lead.branch))
        if form.is_valid():
            lead.assigned_to = form.cleaned_data["assigned_to"]
            lead.save(update_fields=["assigned_to", "updated_at"])
            messages.success(
                request, f"{lead.name} is now with {lead.assigned_to or 'nobody'}."
            )
        else:
            messages.error(request, "Pick someone who works at this branch.")
        return redirect("enquiries:lead_detail", pk=lead.pk)


class FollowUpCreateView(StaffRequiredMixin, CreateView):
    model = FollowUp
    form_class = FollowUpForm
    template_name = "components/form_page.html"

    @cached_property
    def lead(self) -> Enquiry:
        return get_object_or_404(
            services.visible_leads(self.request.user), pk=self.kwargs["pk"]
        )

    def get_context_data(self, **kwargs):
        lead = self.lead
        return super().get_context_data(
            page_title="Log a follow-up",
            page_text=f"{lead.name}, {lead.phone}",
            submit_label="Save follow-up",
            cancel_url=self.get_success_url(),
            **kwargs,
        )

    def form_valid(self, form):
        form.instance.enquiry = self.lead
        form.instance.staff = self.request.user
        self.lead.mark_contacted()
        messages.success(self.request, "Follow-up saved.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("enquiries:lead_detail", args=[self.lead.pk])


class LeadStatusUpdateView(StaffRequiredMixin, View):
    """Moves a lead to another step: from the board by HTMX, or from its own page."""

    def post(self, request, *args, **kwargs):
        lead = get_object_or_404(services.visible_leads(request.user), pk=kwargs["pk"])
        status = request.POST.get("status")
        if status not in Enquiry.Status.values:
            return HttpResponseBadRequest("Unknown status.")
        lead.status = status
        lead.save(update_fields=["status", "updated_at"])
        text = f"{lead.name} moved to {lead.get_status_display()}."
        if request.headers.get("HX-Request"):
            response = HttpResponse(status=204)
            response["HX-Trigger"] = json.dumps({"gainz:toast": text})
            return response
        messages.success(request, text)
        return redirect("enquiries:lead_detail", pk=lead.pk)
