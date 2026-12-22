from django.views.generic import TemplateView


class HomeView(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Real counts from week 3, when members and trainers exist.
        context["stats"] = {"members": 0, "trainers": 0, "branches": 0}
        return context
