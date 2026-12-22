"""Fitness tests, posture and rehab: pages."""

from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DetailView, FormView, ListView, View

from apps.core.mixins import (
    MemberRequiredMixin,
    RoleRequiredMixin,
    TrainerRequiredMixin,
)

from .forms import (
    FitnessAssessmentForm,
    InjuryForm,
    PainCheckInForm,
    PostureResultForm,
    RehabExerciseFormSet,
    RehabPlanForm,
)
from .models import FitnessAssessment, InjuryRecord, PostureAssessment, RehabPlan
from .services import (
    active_clients,
    announce_assessment,
    announce_injury,
    can_clear_injury,
    clear_injury,
    members_visible_to,
    muscles_to_avoid,
    record_pain,
    save_posture_check,
)

BODY_MAP_TEMPLATE = "exercises/_body_map.html"
RETEST_AFTER = timedelta(weeks=6)
PAIN_CHECK_EVERY = timedelta(days=7)


class MemberOrTrainerMixin(RoleRequiredMixin):
    allowed_roles = ("MEMBER", "TRAINER")


def initial_pk(request, name):
    """A number from the address, for a field to start on. The form still checks it."""
    value = request.GET.get(name, "")
    return {name: int(value)} if value.isdecimal() else {}


class AssessmentListView(MemberOrTrainerMixin, ListView):
    template_name = "assessments/list.html"
    context_object_name = "fitness_assessments"
    paginate_by = 12

    def get_members(self):
        """The member, or the trainer's clients, narrowed to one with ?member=."""
        members = members_visible_to(self.request.user)
        chosen = self.request.GET.get("member", "")
        return members.filter(pk=chosen) if chosen.isdecimal() else members

    def get_queryset(self):
        self.members = list(self.get_members().select_related("user"))
        return FitnessAssessment.objects.filter(member__in=self.members).select_related(
            "member__user", "assessor__user"
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        records = {"member__in": self.members}
        context["postures"] = PostureAssessment.objects.filter(
            **records
        ).select_related("member__user")[:6]
        injuries = InjuryRecord.objects.filter(**records).select_related(
            "member__user", "muscle_group", "cleared_by"
        )
        context["open_injuries"] = [
            {"record": injury, "can_clear": can_clear_injury(user, injury)}
            for injury in injuries.filter(is_active=True).prefetch_related(
                "pain_checkins"
            )
        ]
        context["healed_injuries"] = injuries.filter(is_active=False)[:6]
        context["rehab_plans"] = (
            RehabPlan.objects.filter(**records)
            .select_related("member__user", "injury__muscle_group", "created_by")
            .order_by("-start_date")[:6]
        )
        if user.is_trainer():
            context["clients"] = active_clients(user.trainer_profile)
        else:
            context.update(self.get_member_context(user.member_profile))
        return context

    def get_member_context(self, member):
        from apps.exercises.models import MuscleGroup

        last = member.fitness_assessments.first()
        due = last.date + RETEST_AFTER if last else None
        return {
            "next_test": due,
            "is_test_due": bool(due and due <= timezone.localdate()),
            "avoided_muscles": MuscleGroup.objects.filter(
                pk__in=muscles_to_avoid(member)
            ),
        }


class FitnessAssessmentCreateView(TrainerRequiredMixin, CreateView):
    form_class = FitnessAssessmentForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("assessments:list")
    extra_context = {
        "page_title": "New fitness test",
        "page_text": "You can test clients you coach at the moment. "
        "Repeat the test every 6 weeks to see progress.",
        "submit_label": "Save fitness test",
        "cancel_url": reverse_lazy("assessments:list"),
    }

    def get_initial(self):
        return {**super().get_initial(), **initial_pk(self.request, "member")}

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "trainer": self.request.user.trainer_profile,
        }

    def form_valid(self, form):
        form.instance.assessor = self.request.user.trainer_profile
        response = super().form_valid(form)
        test = self.object
        announce_assessment(
            test.member,
            "Your fitness test is in",
            f"You scored {test.fitness_score()} out of 100.",
            reverse("assessments:list"),
        )
        messages.success(
            self.request, f"Fitness test saved. Score: {test.fitness_score()} of 100."
        )
        upper, lower = map(int, test.blood_pressure.split("/"))
        if upper >= 180 or lower >= 120:
            messages.error(
                self.request,
                "This blood pressure is very high. Stop training today and ask the "
                "client to get medical help now.",
            )
        elif upper >= 140 or lower >= 90:
            messages.warning(
                self.request,
                "This blood pressure is high. Ask the client to see a doctor before "
                "hard training.",
            )
        return response


class PostureCheckView(MemberOrTrainerMixin, FormView):
    form_class = PostureResultForm
    template_name = "assessments/posture_check.html"

    def get_initial(self):
        return {**super().get_initial(), **initial_pk(self.request, "member")}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form):
        check = save_posture_check(form.save(commit=False))
        if check.assessor:
            announce_assessment(
                check.member,
                "Your posture check is in",
                f"Result: {check.severity().lower()}.",
                reverse("assessments:posture_report", args=[check.pk]),
            )
        messages.success(self.request, "Posture check saved.")
        return redirect("assessments:posture_report", check.pk)


class PostureReportView(MemberOrTrainerMixin, DetailView):
    template_name = "assessments/posture_report.html"
    context_object_name = "check"

    def get_queryset(self):
        return PostureAssessment.objects.filter(
            member__in=members_visible_to(self.request.user).values("pk")
        ).select_related("member__user", "assessor__user")

    def get_context_data(self, **kwargs):
        check = self.object
        previous = (
            PostureAssessment.objects.filter(
                member=check.member, date__lte=check.date, pk__lt=check.pk
            )
            .order_by("-date", "-pk")
            .first()
        )
        before = {
            finding["field"]: finding["degrees"]
            for finding in (previous.findings if previous else [])
        }
        return super().get_context_data(
            findings=[
                {**finding, "before": before.get(finding["field"])}
                for finding in check.findings
            ],
            advice=check.recommendations.splitlines(),
            previous=previous,
            **kwargs,
        )


class InjuryReportView(MemberRequiredMixin, CreateView):
    form_class = InjuryForm
    template_name = "assessments/injury_form.html"
    success_url = reverse_lazy("assessments:list")

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "member": self.request.user.member_profile,
        }

    def get_context_data(self, **kwargs):
        try:
            get_template(BODY_MAP_TEMPLATE)
            body_map = BODY_MAP_TEMPLATE
        except TemplateDoesNotExist:
            body_map = None
        return super().get_context_data(body_map=body_map, **kwargs)

    def form_valid(self, form):
        form.instance.member = self.request.user.member_profile
        response = super().form_valid(form)
        announce_injury(self.object)
        messages.success(
            self.request,
            "Injury saved. New programs will leave out exercises for this area.",
        )
        if self.object.pain_level >= 7:
            messages.warning(
                self.request,
                "Pain of 7 or more needs a doctor or physiotherapist before you train.",
            )
        return response


class InjuryResolveView(MemberOrTrainerMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        injury = get_object_or_404(
            InjuryRecord.objects.select_related("member__user", "muscle_group"),
            pk=pk,
            is_active=True,
            member__in=members_visible_to(request.user).values("pk"),
        )
        try:
            clear_injury(injury, request.user)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(
                request, "Injury cleared. Programs can include this muscle again."
            )
        return redirect("assessments:list")


class RehabPlanCreateView(TrainerRequiredMixin, CreateView):
    form_class = RehabPlanForm
    template_name = "assessments/rehab_form.html"

    def get_initial(self):
        return {**super().get_initial(), **initial_pk(self.request, "injury")}

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "trainer": self.request.user.trainer_profile,
        }

    def get_formset(self):
        return RehabExerciseFormSet(
            self.request.POST if self.request.method == "POST" else None,
            trainer=self.request.user.trainer_profile,
        )

    def get_context_data(self, **kwargs):
        kwargs.setdefault("formset", self.get_formset())
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        formset = self.get_formset()
        if not formset.is_valid():
            return self.render_to_response(
                self.get_context_data(form=form, formset=formset)
            )
        with transaction.atomic():
            plan = form.save(commit=False)
            plan.member = plan.injury.member
            plan.created_by = self.request.user
            plan.save()
            exercises = formset.save(commit=False)
            for order, exercise in enumerate(exercises, start=1):
                exercise.plan, exercise.order = plan, order
                exercise.save()
        self.object = plan
        announce_assessment(
            plan.member,
            "You have a rehab plan",
            f"{self.request.user} made a {plan.weeks}-week plan for you.",
            reverse("assessments:rehab_detail", args=[plan.pk]),
        )
        messages.success(self.request, "Rehab plan saved. The member can see it now.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse("assessments:rehab_detail", args=[self.object.pk])


class RehabPlanDetailView(MemberOrTrainerMixin, DetailView):
    template_name = "assessments/rehab_detail.html"
    context_object_name = "plan"

    def get_queryset(self):
        return (
            RehabPlan.objects.filter(
                member__in=members_visible_to(self.request.user).values("pk")
            )
            .select_related("member__user", "injury__muscle_group", "created_by")
            .prefetch_related("exercises__exercise__primary_muscle")
        )

    def get_context_data(self, **kwargs):
        injury = self.object.injury
        checkins = list(injury.pain_checkins.all()[:12])
        last = checkins[0].date if checkins else injury.started_on
        return super().get_context_data(
            checkins=checkins,
            is_pain_check_due=injury.is_active
            and last + PAIN_CHECK_EVERY <= timezone.localdate(),
            can_clear=can_clear_injury(self.request.user, injury),
            end_date=self.object.start_date + timedelta(weeks=self.object.weeks),
            **kwargs,
        )


class PainCheckInView(MemberRequiredMixin, CreateView):
    form_class = PainCheckInForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("assessments:list")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_member():
            self.injury = get_object_or_404(
                InjuryRecord.objects.select_related("muscle_group", "member__user"),
                pk=kwargs["pk"],
                member=request.user.member_profile,
                is_active=True,
            )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            page_title="Log your pain",
            page_text=f"{self.injury.muscle_group}. Once a week is enough. "
            "A second entry today replaces the first.",
            submit_label="Save pain level",
            cancel_url=reverse("assessments:list"),
            **kwargs,
        )

    def form_valid(self, form):
        checkin = record_pain(
            self.injury,
            form.cleaned_data["pain_level"],
            form.cleaned_data["notes"],
        )
        messages.success(self.request, "Pain level saved.")
        if checkin.pain_level >= 7:
            messages.warning(
                self.request,
                "Pain of 7 or more needs a doctor or physiotherapist before you train.",
            )
        plan = self.injury.rehab_plans.first()
        return redirect(plan_url(plan) if plan else self.success_url)


def plan_url(plan):
    return reverse("assessments:rehab_detail", args=[plan.pk])
