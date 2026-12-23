"""Workout logger: views."""

import json
from datetime import date

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, ListView

from apps.core.mixins import MemberRequiredMixin, RoleRequiredMixin
from apps.core.utils import day_from_param
from apps.exercises.services import exercise_choices, visible_exercises

from .forms import SetLogForm, WorkoutSessionForm, error_lines
from .models import SetLog, WorkoutSession
from .services import (
    MAX_SYNC_ROWS,
    current_records,
    discard_workout,
    exercise_history,
    find_plateaus,
    finish_workout,
    log_set,
    logger_data,
    month_calendar,
    muscle_volume_heatmap,
    remove_set,
    session_plan,
    start_workout,
    strength_history,
    sync_sets,
    visible_sessions,
    with_totals,
)


def session_totals(session: WorkoutSession) -> dict:
    return {
        "volume": session.total_volume(),
        "set_count": session.sets.exclude(set_type=SetLog.SetType.WARM_UP).count(),
    }


class StartWorkoutView(MemberRequiredMixin, View):
    """Starts from a program day, for one exercise, or empty."""

    http_method_names = ["post"]

    def post(self, request):
        from apps.programs.models import ProgramDay
        from apps.programs.services import has_full_access, visible_programs

        day = None
        if day_id := request.POST.get("program_day"):
            days = ProgramDay.objects.filter(
                week__program__in=visible_programs(request.user)
            ).select_related("week__program")
            day = get_object_or_404(days, pk=day_id if day_id.isdigit() else 0)
            if not has_full_access(request.user, day.week.program):
                messages.warning(
                    request, "This program opens with any active membership."
                )
                return redirect("billing:plans")
        session, created = start_workout(request.user.member_profile, day)
        if not created:
            messages.info(request, "You already have a workout open. Here it is.")
        url = reverse("workouts:logger", args=[session.pk])
        exercise = request.POST.get("exercise", "")
        return redirect(f"{url}?exercise={exercise}" if exercise.isdigit() else url)


class WorkoutLoggerView(MemberRequiredMixin, DetailView):
    template_name = "workouts/logger.html"
    context_object_name = "session"

    def get_queryset(self):
        return WorkoutSession.objects.filter(
            member=self.request.user.member_profile
        ).select_related("member__user", "program_day__week__program")

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if self.object.ended_at:
            return redirect("workouts:summary", self.object.pk)
        return self.render_to_response(self.get_context_data(object=self.object))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        session = self.object
        plan = session_plan(session)
        chosen = self.request.GET.get("exercise", "")
        if not chosen.isdigit():
            waiting = [one for one in plan if one["done"] < one["item"].sets]
            chosen = waiting[0]["exercise"].pk if waiting else ""
        context.update(
            plan=plan,
            sets=session.sets.select_related("exercise").order_by("-created_at", "-id"),
            exercise_groups=exercise_choices(self.request.user),
            chosen=str(chosen),
            set_form=SetLogForm(user=self.request.user),
            finish_form=WorkoutSessionForm(instance=session),
            logger_data=logger_data(session, plan),
            **session_totals(session),
        )
        return context


class AddSetView(MemberRequiredMixin, CreateView):
    """Adds a set and answers with its row. A record also fires confetti."""

    http_method_names = ["post"]
    form_class = SetLogForm

    def get_session(self):
        return get_object_or_404(
            self.request.user.member_profile.workout_sessions.select_related(
                "member__user", "program_day"
            ),
            pk=self.kwargs["pk"],
            ended_at__isnull=True,
        )

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def post(self, request, *args, **kwargs):
        self.object = None
        self.session = self.get_session()
        if set_id := request.POST.get("remove_set"):
            sets = self.session.sets.select_related("session__member", "exercise")
            remove_set(get_object_or_404(sets, pk=set_id if set_id.isdigit() else 0))
            return self.respond("workouts/_set_list.html")
        # A set whose answer got lost is sent again with the same id.
        client_id = request.POST.get("client_id")
        if client_id and self.session.sets.filter(client_id=client_id).exists():
            return self.respond("workouts/_set_list.html", retarget="#set-list")
        return super().post(request, *args, **kwargs)

    def respond(self, template, retarget="", trigger=None, **context):
        if not self.request.headers.get("HX-Request"):
            return redirect("workouts:logger", self.session.pk)
        context.update(
            session=self.session,
            plan=session_plan(self.session),
            sets=self.session.sets.select_related("exercise").order_by(
                "-created_at", "-id"
            ),
            is_partial=True,
            **session_totals(self.session),
        )
        response = render(self.request, template, context)
        if retarget:
            response["HX-Retarget"] = retarget
            response["HX-Reswap"] = "outerHTML"
        if trigger:
            response["HX-Trigger"] = json.dumps(trigger)
        return response

    def form_valid(self, form):
        set_log = form.save(commit=False)
        set_log.session = self.session
        set_log.client_id = form.cleaned_data["client_id"] or None
        records = log_set(set_log, form.cleaned_data["rest_seconds"])
        trigger = None
        if records:
            names = " and ".join(
                record.get_record_type_display().lower() for record in records
            )
            text = f"New record for {set_log.exercise}: {names}"
            trigger = {"gainz:confetti": True, "gainz:toast": text}
        return self.respond(
            "workouts/_set_added.html",
            trigger=trigger,
            set=set_log,
            is_pr=bool(records),
        )

    def form_invalid(self, form):
        errors = error_lines(form)
        if not self.request.headers.get("HX-Request"):
            messages.error(self.request, " ".join(errors))
            return redirect("workouts:logger", self.session.pk)
        response = render(
            self.request, "workouts/_set_errors.html", {"set_errors": errors}
        )
        response["HX-Retarget"] = "#set-errors"
        response["HX-Reswap"] = "outerHTML"
        return response


class FinishWorkoutView(MemberRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        session = get_object_or_404(request.user.member_profile.workout_sessions, pk=pk)
        if session.ended_at:
            return redirect("workouts:summary", pk)
        if "discard" in request.POST:
            discard_workout(session)
            messages.success(request, "The workout is discarded.")
            return redirect("workouts:history")
        if not session.sets.exists():
            messages.warning(request, "Log at least one set, or discard the workout.")
            return redirect("workouts:logger", pk)
        form = WorkoutSessionForm(request.POST, instance=session)
        if not form.is_valid():
            errors = error_lines(form)
            messages.error(request, " ".join(errors))
            return redirect("workouts:logger", pk)
        finish_workout(form.save(commit=False))
        messages.success(request, "Workout saved.")
        return redirect("workouts:summary", pk)


class WorkoutSummaryView(RoleRequiredMixin, DetailView):
    """For the member, and for the trainer who coaches them."""

    allowed_roles = ("MEMBER", "TRAINER")
    template_name = "workouts/summary.html"
    context_object_name = "session"

    def get_queryset(self):
        return visible_sessions(self.request.user)

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if self.object.ended_at is None:
            return redirect("workouts:logger", self.object.pk)
        return self.render_to_response(self.get_context_data(object=self.object))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        session = self.object
        history = exercise_history(session.member)
        groups: dict[int, dict] = {}
        for one in session.sets.select_related("exercise"):
            past = history.get(one.exercise_id)
            # An older workout has no say in what comes next.
            is_latest = past and past["sets"][0].session_id == session.pk
            group = groups.setdefault(
                one.exercise_id,
                {
                    "exercise": one.exercise,
                    "sets": [],
                    "next_weight": past["suggestion"] if is_latest else None,
                },
            )
            group["sets"].append(one)
        context.update(
            groups=list(groups.values()),
            records=[
                one for group in groups.values() for one in group["sets"] if one.is_pr
            ],
            heatmap=muscle_volume_heatmap(session),
            is_owner=self.request.user.is_member(),
            just_finished=(timezone.now() - session.ended_at).total_seconds() < 120,
            **session_totals(session),
        )
        return context


class WorkoutHistoryView(MemberRequiredMixin, ListView):
    template_name = "workouts/history.html"
    context_object_name = "sessions"
    paginate_by = 12

    def get_month(self) -> date:
        """First day of ?month=2026-12, or of this month."""
        this_month = timezone.localdate().replace(day=1)
        month = day_from_param(f"{self.request.GET.get('month', '')}-01")
        if month is None or month.year < 2000 or month > this_month:
            return this_month
        return month

    def get_queryset(self):
        self.month = self.get_month()
        member = self.request.user.member_profile
        return with_totals(
            member.workout_sessions.filter(
                ended_at__isnull=False,
                started_at__year=self.month.year,
                started_at__month=self.month.month,
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.request.user.member_profile
        month, year = self.month.month, self.month.year
        before = date(year - (month == 1), 12 if month == 1 else month - 1, 1)
        after = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
        context.update(
            month=self.month,
            previous_month=before,
            next_month=after if after <= timezone.localdate() else None,
            calendar=month_calendar(member, year, month),
            open_session=member.workout_sessions.filter(ended_at__isnull=True).first(),
            has_any=member.workout_sessions.filter(ended_at__isnull=False).exists(),
            plateaus=find_plateaus(member),
            heatmap=muscle_volume_heatmap(member),
        )
        return context


class PersonalRecordsView(MemberRequiredMixin, ListView):
    template_name = "workouts/records.html"
    context_object_name = "records"
    paginate_by = 12

    def get_queryset(self):
        return current_records(self.request.user.member_profile)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if slug := self.request.GET.get("exercise"):
            exercise = get_object_or_404(
                visible_exercises(self.request.user), slug=slug
            )
            context["exercise"] = exercise
            context["history"] = strength_history(
                self.request.user.member_profile, exercise
            )
        return context


class OfflineSyncView(MemberRequiredMixin, View):
    """Takes {"sets": [...]} as JSON and says which sets are saved or refused."""

    http_method_names = ["post"]

    def post(self, request):
        try:
            rows = json.loads(request.body)["sets"]
        except (ValueError, KeyError, TypeError):
            rows = None
        if not isinstance(rows, list) or len(rows) > MAX_SYNC_ROWS:
            return JsonResponse({"error": "Send a list of sets."}, status=400)
        return JsonResponse(sync_sets(request.user.member_profile, rows))
