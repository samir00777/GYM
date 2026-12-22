from django.http import HttpResponse
from django.views.generic import TemplateView


class HomeView(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            stats={"members": 0, "trainers": 0, "branches": 0}, **kwargs
        )


AboutView = BranchListView = BranchDetailView = ContactView = FAQView = HomeView
CareersView = StoriesView = ProtectedMediaView = HomeView


def healthcheck(request, **kwargs):
    return HttpResponse("ok")


manifest_view = service_worker_view = offline_view = robots_view = healthcheck
