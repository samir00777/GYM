"""Fitness programs and workout of the day: views."""

from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
)

from apps.core.mixins import (
    HTMXTemplateMixin,
    MemberRequiredMixin,
    TrainerRequiredMixin,
)
from apps.exercises.services import exercise_choices, visible_exercises

from .forms import (
    EnrollForm,
    ProgramFilterForm,
    ProgramForm,
    ProgramGeneratorForm,
    ProgramPlanForm,
    WODScoreForm,
)
from .models import DailyWorkout, Program, WODScore
from .services import (
    enroll_member,
    generate_program,
    has_full_access,
    new_program_slug,
    program_weeks,
    read_program_plan,
    render_program_pdf,
    safe_exercises,
    save_program_plan,
    swap_library,
    visible_programs,
    week_plan,
    wod_scoreboard,
)

PREMIUM_TEXT = "This is a premium program. It opens with any active membership."


def avoided_muscles(user) -> set[int]:
    """Muscle ids the visitor should not load; empty for anyone but members."""
    if not (user.is_authenticated and user.is_member()):
        return set()
    from apps.assessments.services import muscles_to_avoid

    return set(muscles_to_avoid(user.member_profile))


class ProgramListView(HTMXTemplateMixin, ListView):
    template_name = "programs/program_list.html"
    partial_template_name = "programs/_program_results.html"
    context_object_name = "programs"
    paginate_by = 12

    def get_queryset(self):
        self.filter_form = ProgramFilterForm(self.request.GET)
        published = Program.objects.filter(
            is_published=True, generated_for__isnull=True
        ).select_related("category", "author")
        return self.filter_form.filter_queryset(published)

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter_form=self.filter_form, **kwargs)


class ProgramDetailView(DetailView):
    template_name = "programs/program_detail.html"
    context_object_name = "program"

    def get_queryset(self):
        return visible_programs(self.request.user).prefetch_related(program_weeks())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user, program = self.request.user, self.object
        full_access = has_full_access(user, program)
        weeks = list(program.weeks.all())
        open_weeks = weeks if full_access else weeks[:1]
        wanted = self.request.GET.get("week", "")
        week = next(
            (week for week in open_weeks if str(week.week_number) == wanted),
            open_weeks[0] if open_weeks else None,
        )
        avoid_ids = avoided_muscles(user)
        library = swap_library() if avoid_ids else []
        days = [
            {
                "day": day,
                "lines": safe_exercises(day.exercises.all(), avoid_ids, library),
            }
            for day in (week.days.all() if week else [])
        ]
        context.update(
            weeks=weeks,
            open_weeks=open_weeks,
            week=week,
            days=days,
            full_access=full_access,
            has_swaps=any(line["replaces"] for day in days for line in day["lines"]),
        )
        if user.is_authenticated and user.is_member():
            context["enrollment"] = user.member_profile.enrollments.filter(
                program=program, is_active=True
            ).first()
        return context


class ProgramPDFView(View):
    def get(self, request, slug):
        program = get_object_or_404(visible_programs(request.user), slug=slug)
        if not has_full_access(request.user, program):
            messages.warning(request, PREMIUM_TEXT)
            return redirect(program)
        response = HttpResponse(
            render_program_pdf(program), content_type="application/pdf"
        )
        response["Content-Disposition"] = f'attachment; filename="{program.slug}.pdf"'
        return response


class EnrollView(MemberRequiredMixin, FormView):
    form_class = EnrollForm
    template_name = "components/form_page.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_member():
            self.program = get_object_or_404(
                visible_programs(request.user), slug=kwargs["slug"]
            )
            if not has_full_access(request.user, self.program):
                messages.warning(request, PREMIUM_TEXT)
                return redirect("billing:plans")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        current = (
            self.request.user.member_profile.enrollments.filter(is_active=True)
            .select_related("program")
            .first()
        )
        text = (
            f"{self.program.duration_weeks} weeks, "
            f"{self.program.days_per_week} training days a week."
        )
        if current and current.program_id == self.program.pk:
            text += " You are on this program now. Starting again resets it to week 1."
        elif current:
            text += f" It replaces your current program, {current.program}."
        return super().get_context_data(
            page_title=f"Start {self.program.title}",
            page_text=text,
            submit_label="Start this program",
            cancel_url=self.program.get_absolute_url(),
            **kwargs,
        )

    def form_valid(self, form):
        start = form.cleaned_data["start_date"]
        enroll_member(self.request.user.member_profile, self.program, start)
        when = "today" if start == timezone.localdate() else f"on {start:%d %b}"
        messages.success(self.request, f"{self.program.title} starts {when}.")
        return redirect("programs:my_program")


class MyProgramView(MemberRequiredMixin, TemplateView):
    template_name = "programs/my_program.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.request.user.member_profile
        enrollment = (
            member.enrollments.filter(is_active=True).select_related("program").first()
        )
        context.update(
            enrollment=enrollment,
            own_programs=member.generated_programs.all()[:6],
        )
        if enrollment is None:
            return context
        today = timezone.localdate()
        length = enrollment.program.duration_weeks * 7
        day = enrollment.today_workout()
        context.update(
            week_number=enrollment.current_week(),
            week=week_plan(enrollment),
            starts_later=enrollment.start_date > today,
            is_over=(today - enrollment.start_date).days >= length,
            day=day,
        )
        if day:
            items = day.exercises.select_related(
                "exercise__primary_muscle", "scaled_alternative__primary_muscle"
            ).prefetch_related(
                "exercise__synergists",
                "exercise__equipment",
                "scaled_alternative__synergists",
            )
            lines = safe_exercises(items, avoided_muscles(self.request.user))
            sessions = member.workout_sessions
            context.update(
                lines=lines,
                has_swaps=any(line["replaces"] for line in lines),
                open_session=sessions.filter(ended_at__isnull=True).first(),
                done_session=sessions.filter(
                    program_day=day, ended_at__isnull=False, started_at__date=today
                ).first(),
            )
        return context


class WODView(TemplateView):
    template_name = "programs/wod.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        try:
            day = date.fromisoformat(self.request.GET.get("date", ""))
        except ValueError:
            day = today
        posted = DailyWorkout.objects.filter(date__lte=today)
        wod = posted.filter(date=day).first()
        context.update(
            wod=wod,
            day=day,
            today=today,
            recent=posted.exclude(date=day)[:7],
        )
        if wod is None:
            return context
        context["scoreboard"] = wod_scoreboard(wod)
        user = self.request.user
        if user.is_authenticated and user.is_member():
            own = wod.scores.filter(member=user.member_profile).first()
            context["own_score"] = own
            context["score_form"] = WODScoreForm(wod=wod, instance=own)
        return context


class WODScoreCreateView(MemberRequiredMixin, CreateView):
    """Post a score. A second post changes the first one."""

    form_class = WODScoreForm
    template_name = "components/form_page.html"

    def get_wod(self):
        return get_object_or_404(
            DailyWorkout, pk=self.kwargs["pk"], date__lte=timezone.localdate()
        )

    def get_form_kwargs(self):
        self.wod = self.get_wod()
        own = WODScore.objects.filter(
            daily_workout=self.wod, member=self.request.user.member_profile
        ).first()
        return {**super().get_form_kwargs(), "wod": self.wod, "instance": own}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            page_title="Post your score",
            page_text=f"{self.wod.title}, {self.wod.date:%d %b %Y}",
            submit_label="Post score",
            cancel_url=self.wod.get_absolute_url(),
        )
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        WODScore.objects.update_or_create(
            daily_workout=self.wod,
            member=self.request.user.member_profile,
            defaults={name: data[name] for name in ("score", "is_rx", "notes")},
        )
        messages.success(self.request, "Your score is on the board.")
        return redirect(self.wod)


class ProgramGeneratorView(MemberRequiredMixin, FormView):
    form_class = ProgramGeneratorForm
    template_name = "programs/generator.html"

    def get_initial(self):
        member = self.request.user.member_profile
        return {
            "goal": member.goal,
            "level": member.experience_level,
            "days": 3,
            "equipment": Program.EquipmentLevel.FULL_GYM,
            "injuries": avoided_muscles(self.request.user),
        }

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            has_injuries=bool(avoided_muscles(self.request.user)), **kwargs
        )

    def form_valid(self, form):
        data = form.cleaned_data
        avoid_ids = {muscle.pk for muscle in data["injuries"]}
        # A reported injury counts even if its box was cleared here.
        avoid_ids |= avoided_muscles(self.request.user)
        try:
            program = generate_program(
                self.request.user.member_profile,
                goal=data["goal"],
                days=data["days"],
                equipment=data["equipment"],
                level=data["level"],
                minutes=data["minutes"],
                avoid_ids=avoid_ids,
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(
            self.request, "Your program is ready. Look through it, then start it."
        )
        return redirect(program)


class ProgramBuilderView(TrainerRequiredMixin, CreateView):
    """One page to write a program. ?program=<slug> opens one of your own to edit."""

    form_class = ProgramForm
    template_name = "programs/program_builder.html"

    @cached_property
    def program(self):
        slug = self.request.GET.get("program")
        return get_object_or_404(self.own_programs(), slug=slug) if slug else None

    def get_form_kwargs(self):
        self.object = self.program
        return super().get_form_kwargs()

    def get_initial(self):
        if self.program:
            return {}
        return {"duration_weeks": 4, "days_per_week": 3, "minutes_per_session": 60}

    def own_programs(self):
        return self.request.user.programs.filter(generated_for__isnull=True)

    def get_plan(self, data=None):
        """The weeks, days and exercises below the program details."""
        user = self.request.user
        plan = None
        if data is None and self.program:
            plan = read_program_plan(self.program)
        elif data is None:
            blank = {"title": "", "notes": "", "exercises": [{}]}
            repeat = {"focus": "", "is_deload": False, "days": None}
            plan = [{**repeat, "days": [blank] * 3}, *[repeat] * 3]
        return ProgramPlanForm(
            data,
            choices=exercise_choices(user),
            exercises=visible_exercises(user).in_bulk(),
            plan=plan,
        )

    def get_context_data(self, **kwargs):
        if "plan" not in kwargs:
            posted = self.request.POST if self.request.method == "POST" else None
            kwargs["plan"] = self.get_plan(posted)
        return super().get_context_data(
            own_programs=self.own_programs().order_by("-updated_at")[:12], **kwargs
        )

    def form_valid(self, form):
        plan = self.get_plan(self.request.POST)
        weeks = form.cleaned_data["duration_weeks"]
        if not plan.is_valid(weeks, form.cleaned_data["days_per_week"]):
            return self.render_to_response(self.get_context_data(form=form, plan=plan))
        with transaction.atomic():
            program = form.save(commit=False)
            if program.pk is None:
                program.author = self.request.user
                program.slug = new_program_slug(program.title)
            program.save()
            save_program_plan(program, plan.plan())
        if program.is_published:
            text = f"{program} is published. Everyone can find it now."
        else:
            text = f"{program} is saved as a draft. Only you can see it."
        messages.success(self.request, text)
        return redirect(program)
