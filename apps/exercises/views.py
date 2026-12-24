"""Exercise library: views."""

from django.contrib import messages
from django.views.generic import CreateView, DetailView, ListView, TemplateView

from apps.core.mixins import HTMXTemplateMixin, RoleRequiredMixin

from .forms import CustomExerciseForm, ExerciseFilterForm
from .models import Exercise
from .services import (
    muscle_role_levels,
    muscles_with_counts,
    new_exercise_slug,
    trained_by,
    visible_exercises,
)

# What exercises/_exercise_card.html shows, to load it in one go.
CARD_PARTS = ("equipment", "targets", "assists")


class ExerciseListView(HTMXTemplateMixin, ListView):
    template_name = "exercises/exercise_list.html"
    partial_template_name = "exercises/_exercise_results.html"
    context_object_name = "exercises"
    paginate_by = 12

    def get_queryset(self):
        self.filter_form = ExerciseFilterForm(self.request.GET)
        return self.filter_form.filter_queryset(
            visible_exercises(self.request.user).prefetch_related(*CARD_PARTS)
        )

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter_form=self.filter_form, **kwargs)


class ExerciseDetailView(DetailView):
    template_name = "exercises/exercise_detail.html"
    context_object_name = "exercise"

    def get_queryset(self):
        return visible_exercises(self.request.user).prefetch_related(
            "synergists", "stabilizers", "targets", "assists", "equipment"
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exercise = self.object
        context["alternatives"] = exercise.alternatives()
        context["heat"] = muscle_role_levels(exercise)
        for field in ("instructions", "tips", "common_mistakes"):
            context[field] = [
                line.strip()
                for line in getattr(exercise, field).splitlines()
                if line.strip()
            ]
        user = self.request.user
        if user.is_authenticated and user.is_member():
            from apps.workouts.services import current_records

            records = current_records(user.member_profile)
            context["records"] = records.filter(exercise=exercise)
        return context


class MuscleMapView(TemplateView):
    template_name = "exercises/muscle_map.html"

    def get_context_data(self, **kwargs):
        """?muscle= takes a single muscle or a whole group, ?layer=deep the deep layer."""
        context = super().get_context_data(**kwargs)
        groups = list(muscles_with_counts())
        slug = self.request.GET.get("muscle")
        picked = group = None
        for one in groups:
            for muscle in [one, *one.muscles.all()]:
                if muscle.slug == slug:
                    picked, group = muscle, one
        single = picked if picked != group else None
        deep = self.request.GET.get("layer") == "deep"
        context.update(
            groups=groups,
            group=group,
            muscle=picked,
            single=single,
            deep=single.is_deep() if single else deep,
        )
        if picked:
            shown = [single] if single else group.muscles.all()
            context["selected"] = [muscle.slug for muscle in shown]
            most, helps = trained_by(slug)
            visible = visible_exercises(self.request.user).prefetch_related(*CARD_PARTS)
            context["exercises"] = visible.filter(most).distinct()
            context["helpers"] = visible.filter(helps).distinct()
        return context


class CustomExerciseCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = ("MEMBER", "TRAINER")
    model = Exercise
    form_class = CustomExerciseForm
    template_name = "exercises/custom_exercise_form.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form):
        exercise = form.instance
        exercise.is_custom = True
        exercise.created_by = self.request.user
        exercise.slug = new_exercise_slug(exercise.name)
        messages.success(
            self.request, f"{exercise.name} is saved. You can log it in a workout now."
        )
        return super().form_valid(form)
