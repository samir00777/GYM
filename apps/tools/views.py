"""Fitness calculators: pages. Open to everybody; saving needs a login."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.views.generic import FormView, TemplateView, View

from apps.core.mixins import HTMXTemplateMixin

from .models import SavedCalculation
from .services import (
    CALCULATORS,
    initial_from_profile,
    save_calculation,
    saved_results,
    set_targets_from_calories,
)


def get_tool(slug):
    if slug not in CALCULATORS:
        raise Http404("There is no calculator with this name.")
    return CALCULATORS[slug]


class ToolsIndexView(TemplateView):
    template_name = "tools/index.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            tools=CALCULATORS.values(),
            saved=saved_results(self.request.user),
            **kwargs,
        )


class CalculatorView(HTMXTemplateMixin, FormView):
    template_name = "tools/calculator.html"
    partial_template_name = "tools/_calculator.html"

    @cached_property
    def tool(self):
        return get_tool(self.kwargs["slug"])

    def get_form_class(self):
        return self.tool.form_class

    def get_initial(self):
        return initial_from_profile(self.request.user)

    def get_context_data(self, **kwargs):
        user = self.request.user
        return super().get_context_data(
            tool=self.tool,
            other_tools=[t for t in CALCULATORS.values() if t is not self.tool],
            saved=saved_results(user, self.tool.slug),
            result_template=f"tools/_result_{self.tool.slug}.html",
            can_set_targets=self.tool.slug == "calories"
            and user.is_authenticated
            and user.is_member(),
            **kwargs,
        )

    def form_valid(self, form):
        """Show the result under the form. Nothing is stored."""
        result = self.tool.run(form.cleaned_data)
        return self.render_to_response(self.get_context_data(form=form, result=result))


class SaveCalculationView(LoginRequiredMixin, View):
    """Saves a result, sets food targets from it, or deletes a saved one."""

    http_method_names = ["post"]

    def handle_no_permission(self):
        # This address only takes POST, so come back to the calculator after login.
        slug = self.request.POST.get("calculator")
        page = (
            reverse("tools:calculator", args=[slug])
            if slug in CALCULATORS
            else reverse("tools:index")
        )
        return redirect_to_login(page)

    def post(self, request):
        if "delete" in request.POST:
            return self.delete_saved(request)
        tool = get_tool(request.POST.get("calculator"))
        form = tool.form_class(request.POST)
        if not form.is_valid():
            messages.error(request, "Check the numbers and calculate again.")
            return redirect("tools:calculator", tool.slug)
        saved = save_calculation(request.user, tool, form.cleaned_data)
        if (
            "set_targets" in request.POST
            and tool.slug == "calories"
            and request.user.is_member()
        ):
            set_targets_from_calories(request.user.member_profile, saved.result)
            messages.success(request, "Saved, and your daily food targets are updated.")
            return redirect("nutrition:targets")
        messages.success(request, "Result saved.")
        return redirect("tools:calculator", tool.slug)

    def delete_saved(self, request):
        pk = request.POST["delete"]
        saved = get_object_or_404(
            SavedCalculation, pk=pk if pk.isdecimal() else 0, user=request.user
        )
        saved.delete()
        messages.success(request, "Result deleted.")
        return redirect("tools:index")
