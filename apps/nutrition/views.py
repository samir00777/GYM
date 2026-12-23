"""Food diary, meal plans, targets and the assistant: pages."""

import json
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.functional import cached_property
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
    HTMXTemplateMixin,
    MemberRequiredMixin,
    RateLimitMixin,
    RoleRequiredMixin,
)
from apps.core.utils import day_from_param

from .forms import (
    AssistantQuestionForm,
    FoodLogForm,
    MealPhotoForm,
    NutritionTargetForm,
)
from .models import (
    DietType,
    Food,
    FoodLog,
    Meal,
    MealPlan,
    NutritionTarget,
    Recipe,
    WaterLog,
)
from .services import (
    add_water,
    answer_nutrition_question,
    default_meal,
    diary_meals,
    estimate_meal_from_photo,
    get_targets,
    macro_targets_for_goal,
    missing_for_targets,
    recent_foods,
    sum_logs,
)

RINGS = [
    ("calories", "Calories", "", "var(--gf-primary)"),
    ("protein_g", "Protein", " g", "var(--gf-accent)"),
    ("carbs_g", "Carbs", " g", "var(--gf-warning)"),
    ("fat_g", "Fat", " g", "var(--gf-secondary)"),
]
WATER_STEPS = [250, 500, -250]


def chosen_day(value) -> date:
    """A date from the address; today when it is missing, wrong or in the future."""
    today = timezone.localdate()
    return min(day_from_param(value) or today, today)


def chosen_meal(value) -> str:
    return value if value in Meal.values else default_meal()


def add_context(request) -> dict:
    """The day and meal that food picked on this page is added to."""
    return {
        "day": chosen_day(request.GET.get("date")),
        "meal": chosen_meal(request.GET.get("meal")),
        "meal_choices": Meal.choices,
        "can_log": request.user.is_member(),
    }


def percent_of(part, whole) -> int:
    return round(float(part) * 100 / whole) if whole else 0


class FoodDiaryView(MemberRequiredMixin, HTMXTemplateMixin, TemplateView):
    template_name = "nutrition/diary.html"
    partial_template_name = "nutrition/_diary.html"

    @cached_property
    def day(self):
        return chosen_day(self.request.GET.get("date"))

    def get_context_data(self, **kwargs):
        member = self.request.user.member_profile
        meals = diary_meals(member, self.day)
        totals = sum_logs(item["log"] for meal in meals for item in meal["items"])
        target = get_targets(member)
        water = WaterLog.objects.filter(member=member, date=self.day).first()
        today = timezone.localdate()
        context = super().get_context_data(**kwargs)
        context.update(add_context(self.request))
        context.update(
            day=self.day,
            previous_day=self.day - timedelta(days=1),
            next_day=self.day + timedelta(days=1) if self.day < today else None,
            is_today=self.day == today,
            meals=meals,
            totals=totals,
            target=target,
            rings=self.get_rings(totals, target) if target else [],
            calories_left=target.calories - totals["calories"] if target else None,
            water_ml=water.ml if water else 0,
            water_percent=(
                percent_of(water.ml, target.water_ml) if water and target else 0
            ),
            water_steps=WATER_STEPS,
            recent=recent_foods(member),
        )
        return context

    def get_rings(self, totals, target):
        return [
            {
                "label": label,
                "percent": percent_of(totals[field], getattr(target, field)),
                "value": f"{round(totals[field])}{unit}",
                "caption": f"of {getattr(target, field)}{unit}",
                "color": color,
            }
            for field, label, unit, color in RINGS
        ]

    def post(self, request, *args, **kwargs):
        """Add water or take a food off the day, then show the diary again."""
        member = request.user.member_profile
        if "remove" in request.POST:
            pk = request.POST["remove"]
            log = get_object_or_404(
                FoodLog.objects.select_related("food"),
                pk=pk if pk.isdecimal() else 0,
                member=member,
            )
            log.delete()
            text = f"{log.food} removed."
        elif request.POST.get("water") in map(str, WATER_STEPS):
            water = add_water(member, self.day, int(request.POST["water"]))
            text = f"Water: {water.ml} ml."
        else:
            text = "Nothing was changed."
        if request.headers.get("HX-Request"):
            response = self.render_to_response(self.get_context_data(**kwargs))
            response["HX-Trigger"] = json.dumps({"gainz:toast": text})
            return response
        messages.success(request, text)
        return redirect(f"{reverse('nutrition:diary')}?date={self.day}")


class FoodSearchView(RoleRequiredMixin, HTMXTemplateMixin, ListView):
    allowed_roles = ("MEMBER", "TRAINER")
    template_name = "nutrition/food_search.html"
    partial_template_name = "nutrition/_food_results.html"
    context_object_name = "foods"
    paginate_by = 12

    def get_queryset(self):
        """Foods whose English or Hindi name has every word, narrowed by diet."""
        foods = Food.objects.all()
        for word in self.request.GET.get("q", "").split()[:6]:
            foods = foods.filter(Q(name__icontains=word) | Q(name_hi__icontains=word))
        diet = self.request.GET.get("diet")
        if diet == "veg":
            foods = foods.filter(is_veg=True)
        elif diet == "jain":
            foods = foods.filter(is_jain=True)
        if self.request.GET.get("indian"):
            foods = foods.filter(is_indian=True)
        return foods

    def get_context_data(self, **kwargs):
        return super().get_context_data(**add_context(self.request), **kwargs)


class AddFoodLogView(MemberRequiredMixin, CreateView):
    form_class = FoodLogForm
    template_name = "components/form_page.html"
    extra_context = {
        "page_title": "Add food",
        "page_text": "Values in the list are typical ones. Yours depend on the recipe.",
        "submit_label": "Add to diary",
        "cancel_url": reverse_lazy("nutrition:diary"),
    }

    def get_initial(self):
        picked = add_context(self.request)
        food = self.request.GET.get("food", "")
        return {
            "date": picked["day"],
            "meal": picked["meal"],
            "food": food if food.isdecimal() else None,
        }

    def form_valid(self, form):
        log = form.save(commit=False)
        log.member = self.request.user.member_profile
        log.save()
        text = f"{log.food} added to {log.get_meal_display().lower()}."
        if self.request.headers.get("HX-Request"):
            return self.quiet_answer(text, changed=True)
        messages.success(self.request, text)
        return redirect(f"{reverse('nutrition:diary')}?date={log.date}")

    def form_invalid(self, form):
        if self.request.headers.get("HX-Request"):
            first = next(iter(form.errors.values()))[0]
            return self.quiet_answer(first, changed=False)
        return super().form_invalid(form)

    def quiet_answer(self, text, *, changed):
        """No new markup: a toast, and a sign for the diary to load itself again."""
        events = {"gainz:toast": text}
        if changed:
            events["gainz:diary"] = True
        return HttpResponse(status=204, headers={"HX-Trigger": json.dumps(events)})


class BarcodeLookupView(MemberRequiredMixin, View):
    def get(self, request):
        """The scanner page, with the food for ?code= when one is given."""
        code = "".join(request.GET.get("code", "").split())
        is_code = code.isdecimal() and 8 <= len(code) <= 14
        food = Food.objects.filter(barcode=code).first() if is_code else None
        context = {
            "code": code,
            "is_code": is_code,
            "food": food,
            "foods": [food] if food else [],
            **add_context(request),
        }
        is_partial = request.headers.get("HX-Request")
        template = "_barcode_result.html" if is_partial else "barcode.html"
        return render(request, f"nutrition/{template}", context)


class MealPhotoLogView(MemberRequiredMixin, FormView):
    form_class = MealPhotoForm
    template_name = "nutrition/meal_photo.html"

    def get_initial(self):
        return {"meal": chosen_meal(self.request.GET.get("meal"))}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            photo_enabled=settings.AI_MEAL_PHOTO_ENABLED, **add_context(self.request)
        )
        return {**context, **kwargs}

    def form_valid(self, form):
        """Show the foods found. The photo is looked at once and then dropped."""
        guesses = estimate_meal_from_photo(form.cleaned_data["photo"])
        return self.render_to_response(
            self.get_context_data(
                form=form,
                is_checked=True,
                is_unavailable=guesses is None,
                guesses=guesses,
                meal=form.cleaned_data["meal"],
            )
        )


def readable_plans(user):
    """Published plans, plus any plan a trainer gave to this member."""
    readable = Q(is_published=True)
    if user.is_member():
        readable |= Q(pk__in=coach_plan_ids(user.member_profile))
    elif user.role == "ADMIN":
        return MealPlan.objects.select_related("author")
    else:
        readable |= Q(author=user)
    return MealPlan.objects.filter(readable).select_related("author")


def coach_plan_ids(member):
    return member.trainer_assignments.filter(
        is_active=True, meal_plan__isnull=False
    ).values("meal_plan")


class MealPlanListView(LoginRequiredMixin, HTMXTemplateMixin, ListView):
    template_name = "nutrition/meal_plans.html"
    partial_template_name = "nutrition/_meal_plans.html"
    context_object_name = "plans"
    paginate_by = 12

    def get_queryset(self):
        plans = readable_plans(self.request.user)
        diet, goal = self.request.GET.get("diet"), self.request.GET.get("goal")
        if diet in DietType.values:
            plans = plans.filter(diet_type=diet)
        if goal in MealPlan.Goal.values:
            plans = plans.filter(goal=goal)
        return plans

    def get_context_data(self, **kwargs):
        user = self.request.user
        coach_plans = (
            MealPlan.objects.filter(pk__in=coach_plan_ids(user.member_profile))
            if user.is_member()
            else []
        )
        return super().get_context_data(
            diets=DietType.choices,
            goals=MealPlan.Goal.choices,
            coach_plans=coach_plans,
            recipes=Recipe.objects.all()[:24],
            **kwargs,
        )


class MealPlanDetailView(LoginRequiredMixin, DetailView):
    template_name = "nutrition/meal_plan_detail.html"
    context_object_name = "plan"

    def get_queryset(self):
        return readable_plans(self.request.user)

    def get_context_data(self, **kwargs):
        days = {}
        for item in self.object.items.select_related("food", "recipe"):
            day = days.setdefault(item.day, {"calories": 0, "protein": 0, "meals": {}})
            if item.food:
                macros = item.food.macros_for(item.quantity)
                calories, protein = macros["calories"], macros["protein_g"]
            elif item.recipe:
                calories = round(item.recipe.calories * item.quantity)
                protein = round(item.recipe.protein_g * item.quantity, 1)
            else:
                continue
            day["calories"] += calories
            day["protein"] += protein
            day["meals"].setdefault(item.meal, []).append(
                {"item": item, "calories": calories, "protein": protein}
            )
        user = self.request.user
        return super().get_context_data(
            days=[
                {
                    "number": number,
                    "calories": day["calories"],
                    "protein": round(day["protein"]),
                    "meals": [
                        {"value": value, "label": label, "items": day["meals"][value]}
                        for value, label in Meal.choices
                        if value in day["meals"]
                    ],
                }
                for number, day in sorted(days.items())
            ],
            today=timezone.localdate(),
            can_log=user.is_member(),
            **kwargs,
        )


class RecipeDetailView(LoginRequiredMixin, DetailView):
    model = Recipe
    template_name = "nutrition/recipe_detail.html"
    context_object_name = "recipe"

    def get_context_data(self, **kwargs):
        recipe = self.object
        plans = readable_plans(self.request.user).filter(items__recipe=recipe)
        return super().get_context_data(
            ingredients=[x for x in recipe.ingredients.splitlines() if x.strip()],
            steps=[x for x in recipe.steps.splitlines() if x.strip()],
            plans=plans.distinct(),
            **kwargs,
        )


class NutritionTargetView(MemberRequiredMixin, UpdateView):
    form_class = NutritionTargetForm
    template_name = "nutrition/targets.html"
    success_url = reverse_lazy("nutrition:diary")

    def get_object(self, queryset=None):
        """The member's targets, or unsaved ones worked out from the profile."""
        member = self.request.user.member_profile
        return get_targets(member) or NutritionTarget(member=member)

    def get_context_data(self, **kwargs):
        member = self.request.user.member_profile
        return super().get_context_data(
            missing=missing_for_targets(member),
            worked_out=macro_targets_for_goal(member),
            member=member,
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        if "recalculate" in request.POST:
            if self.get_object().recalculate():
                messages.success(request, "Targets worked out from your profile.")
            else:
                messages.error(request, "Your profile lacks some data for this.")
            return redirect("nutrition:targets")
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        messages.success(self.request, "Targets saved.")
        return super().form_valid(form)


class NutritionAssistantView(
    MemberRequiredMixin, RateLimitMixin, HTMXTemplateMixin, FormView
):
    rate_scope, rate_limit = "assistant", 60
    form_class = AssistantQuestionForm
    template_name = "nutrition/assistant.html"
    partial_template_name = "nutrition/_answer.html"
    extra_context = {
        "examples": [
            "What is left for today?",
            "How much protein should I eat?",
            "What can I eat before training?",
            "Jain protein foods",
            "How many calories in masala dosa?",
            "How do I lose fat?",
        ]
    }

    def form_valid(self, form):
        question = form.cleaned_data["question"]
        answer = answer_nutrition_question(self.request.user.member_profile, question)
        return self.render_to_response(
            self.get_context_data(form=form, question=question, answer=answer)
        )
