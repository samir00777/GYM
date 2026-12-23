"""Body progress and habits: views."""

from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, FormView, TemplateView

from apps.core.mixins import MemberRequiredMixin, RoleRequiredMixin
from apps.core.models import SiteSetting
from apps.core.utils import day_from_param, delete_file_later

from .forms import (
    HabitForm,
    HabitLogForm,
    MeasurementForm,
    ProgressPhotoForm,
    WearableImportForm,
)
from .models import ProgressPhoto
from .services import (
    STANDARD_RATIOS,
    add_default_habits,
    build_monthly_recap,
    habit_week,
    import_wearable_csv,
    log_habit,
    measurement_series,
    photos_visible_to,
    save_measurement,
    strength_level,
    weight_trend,
)

RANGES = [(30, "30 days"), (90, "90 days"), (180, "6 months"), (365, "1 year")]


def first_errors(form) -> str:
    return " ".join(error for field in form.errors.values() for error in field)


class ProgressDashboardView(MemberRequiredMixin, TemplateView):
    template_name = "progress/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.request.user.member_profile
        wanted = self.request.GET.get("days", "")
        days = int(wanted) if wanted in {str(n) for n, _ in RANGES} else 90
        weights = weight_trend(member, days)
        waist = measurement_series(member, "waist_cm", days)
        body_fat = measurement_series(member, "body_fat_percent", days)
        latest = member.measurements.filter(weight_kg__isnull=False).first()
        context.update(
            days=days,
            ranges=RANGES,
            weights=weights,
            waist=waist,
            body_fat=body_fat,
            chart_data={
                "weight": [
                    {
                        "date": row["date"].isoformat(),
                        "value": float(row["weight"]),
                        "average": float(row["average"]),
                    }
                    for row in weights
                ],
                "waist": self.points(waist),
                "body_fat": self.points(body_fat),
            },
            latest=latest,
            change=weights[-1]["weight"] - weights[0]["weight"] if weights else None,
            measurements=member.measurements.all()[:12],
            habits=habit_week(member),
        )
        return context

    @staticmethod
    def points(series):
        return [
            {"date": row["date"].isoformat(), "value": float(row["value"])}
            for row in series
        ]


class MeasurementCreateView(MemberRequiredMixin, CreateView):
    form_class = MeasurementForm
    template_name = "components/form_page.html"
    extra_context = {
        "page_title": "Add measurements",
        "page_text": "Fill in what you measured. Weigh yourself at the same time of day "
        "for a fair comparison.",
        "submit_label": "Save measurements",
        "cancel_url": reverse_lazy("progress:dashboard"),
    }

    def form_valid(self, form):
        values = dict(form.cleaned_data)
        save_measurement(self.request.user.member_profile, values.pop("date"), values)
        messages.success(self.request, "Your measurements are saved.")
        return redirect("progress:dashboard")


class PhotoUploadView(MemberRequiredMixin, CreateView):
    form_class = ProgressPhotoForm
    template_name = "components/form_page.html"
    extra_context = {
        "page_title": "Add a progress photo",
        "page_text": "Only you and your assigned trainer can see your photos. Same light "
        "and same distance make them easier to compare.",
        "submit_label": "Save photo",
        "cancel_url": reverse_lazy("progress:photo_compare"),
    }

    def form_valid(self, form):
        form.instance.member = self.request.user.member_profile
        form.save()
        messages.success(self.request, "Your photo is saved.")
        return redirect("progress:photo_compare")


class PhotoCompareView(RoleRequiredMixin, TemplateView):
    """Two photos side by side on a slider. A trainer opens ?member=<id> of a client."""

    allowed_roles = ("MEMBER", "TRAINER")
    template_name = "progress/photos.html"

    def get_member(self):
        user = self.request.user
        if user.is_member():
            return user.member_profile
        from apps.members.models import MemberProfile

        pk = self.request.GET.get("member", "")
        clients = MemberProfile.objects.filter(
            trainer_assignments__trainer=user.trainer_profile,
            trainer_assignments__is_active=True,
        ).select_related("user")
        return get_object_or_404(clients, pk=pk if pk.isdigit() else 0)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.get_member()
        poses = dict(ProgressPhoto.Pose.choices)
        photos = list(photos_visible_to(self.request.user, member))
        pose = self.request.GET.get("pose")
        if pose not in poses:
            pose = photos[0].pose if photos else ProgressPhoto.Pose.FRONT
        same_pose = [photo for photo in photos if photo.pose == pose]
        by_id = {str(photo.pk): photo for photo in same_pose}
        before = by_id.get(self.request.GET.get("before"))
        after = by_id.get(self.request.GET.get("after"))
        if len(same_pose) > 1:
            before, after = before or same_pose[-1], after or same_pose[0]
        context.update(
            member=member,
            is_owner=self.request.user.is_member(),
            photos=photos,
            same_pose=same_pose,
            pose=pose,
            poses=ProgressPhoto.Pose.choices,
            before=before,
            after=after,
        )
        return context

    def post(self, request):
        """Delete one of your own photos, file included."""
        if not request.user.is_member():
            raise Http404
        pk = request.POST.get("delete_photo", "")
        photo = get_object_or_404(
            photos_visible_to(request.user), pk=pk if pk.isdigit() else 0
        )
        photo.delete()
        delete_file_later(photo.image.storage, photo.image.name)
        messages.success(request, "The photo is deleted.")
        return redirect("progress:photo_compare")


class HabitTrackerView(MemberRequiredMixin, TemplateView):
    template_name = "progress/habits.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.request.user.member_profile
        context.update(rows=habit_week(member), today=timezone.localdate())
        context.setdefault("habit_form", HabitForm(member=member))
        return context

    def post(self, request):
        """action is tick, log, add, defaults or remove."""
        member = request.user.member_profile
        action = request.POST.get("action")
        if action == "defaults":
            add_default_habits(member)
            messages.success(request, "Water, sleep and steps are on your list.")
        elif action == "add":
            form = HabitForm(request.POST, member=member)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(habit_form=form))
            form.instance.member = member
            habit = form.save()
            messages.success(request, f"{habit.name} is on your list.")
        else:
            pk = request.POST.get("habit", "")
            habit = get_object_or_404(member.habits, pk=pk if pk.isdigit() else 0)
            return self.change(request, habit, action)
        return redirect("progress:habits")

    def change(self, request, habit, action):
        if action == "remove":
            habit.delete()
            messages.success(request, f"{habit.name} is off your list.")
            return redirect("progress:habits")
        today, error = timezone.localdate(), ""
        if action == "tick":
            log = habit.logs.filter(date=today).first()
            met = log is not None and log.is_met()
            log_habit(habit, today, 0 if met else habit.target)
        else:
            form = HabitLogForm(request.POST)
            if form.is_valid():
                log_habit(habit, today, form.cleaned_data["value"])
            else:
                error = first_errors(form)
        if not request.headers.get("HX-Request"):
            if error:
                messages.error(request, error)
            return redirect("progress:habits")
        rows = habit_week(habit.member, today)
        row = next(row for row in rows if row["habit"].pk == habit.pk)
        return render(request, "progress/_habit.html", {"row": row, "error": error})


class StrengthLevelView(MemberRequiredMixin, TemplateView):
    template_name = "progress/strength.html"

    def get_context_data(self, **kwargs):
        from apps.exercises.models import Exercise

        context = super().get_context_data(**kwargs)
        user = self.request.user
        member = user.member_profile
        table = self.request.GET.get("table", "")
        gender = table if table in ("F", "M") else user.gender
        exercises = Exercise.objects.filter(slug__in=STANDARD_RATIOS, is_custom=False)
        order = list(STANDARD_RATIOS)
        levels = [
            strength_level(member, exercise, gender)
            for exercise in sorted(exercises, key=lambda one: order.index(one.slug))
        ]
        context.update(
            member=member,
            gender=gender if gender in ("F", "M") else "",
            lifts=[level for level in levels if level],
        )
        return context


class WearableImportView(MemberRequiredMixin, FormView):
    form_class = WearableImportForm
    template_name = "progress/import.html"

    def form_valid(self, form):
        try:
            result = import_wearable_csv(
                self.request.user.member_profile, form.cleaned_data["csv_file"]
            )
        except ValidationError as error:
            form.add_error("csv_file", error)
            return self.form_invalid(form)
        if not result["days"]:
            form.add_error(
                "csv_file", "No row had both a date and a number we can use."
            )
            return self.form_invalid(form)
        text = (
            f"Imported {result['days']} days: {result['steps']} with steps, "
            f"{result['sleep']} with sleep, {result['weight']} with weight."
        )
        if result["skipped"]:
            shown = ", ".join(str(number) for number in result["skipped"][:5])
            more = " and more" if len(result["skipped"]) > 5 else ""
            text += f" Skipped rows {shown}{more}: no usable date or number."
        messages.success(self.request, text)
        return redirect("progress:habits")


class MonthlyRecapView(MemberRequiredMixin, TemplateView):
    template_name = "progress/recap.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user, today = self.request.user, timezone.localdate()
        this_month = today.replace(day=1)
        month = day_from_param(f"{self.request.GET.get('month', '')}-01")
        if month is None or month > this_month or month.year < 2000:
            month = this_month
        recap = build_monthly_recap(user.member_profile, month.year, month.month)
        previous = date(month.year - (month.month == 1), (month.month - 2) % 12 + 1, 1)
        following = date(month.year + month.month // 12, month.month % 12 + 1, 1)
        context.update(
            recap=recap,
            previous_month=previous,
            next_month=following if following <= this_month else None,
            is_empty=not (recap["workouts"] or recap["visits"]),
            card={
                "gym": SiteSetting.load().gym_name,
                "name": user.first_name,
                "month": f"{month:%B %Y}",
                "file": f"recap-{month:%Y-%m}.png",
                "stats": [
                    {"value": f"{recap['workouts']}", "label": "workouts"},
                    {"value": f"{recap['volume_kg']:,.0f}", "label": "kg lifted"},
                    {"value": f"{recap['records']}", "label": "record sets"},
                    {"value": f"{recap['streak']}", "label": "days in a row"},
                ],
                "favourite": recap["top_exercise"],
            },
        )
        return context
