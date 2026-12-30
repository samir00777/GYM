from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps import GenericSitemap
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path

from apps.accounts.views import AdminLoginView
from apps.blog.views import ArticleSitemap
from apps.core.models import Branch
from apps.core.views import stored_media_view
from apps.programs.models import Program
from apps.trainers.models import TrainerProfile

sitemaps = {
    "articles": ArticleSitemap,
    "branches": GenericSitemap({"queryset": Branch.objects.all()}),
    "programs": GenericSitemap(
        {"queryset": Program.objects.filter(is_published=True, generated_for=None)}
    ),
    "trainers": GenericSitemap(
        {"queryset": TrainerProfile.objects.filter(user__is_active=True)}
    ),
}

urlpatterns = [
    path("admin/login/", AdminLoginView.as_view()),
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("", include("apps.core.urls")),
    path("", include("apps.accounts.urls")),
    path("google/", include("apps.google_login.urls")),
    path("members/", include("apps.members.urls")),
    path("trainers/", include("apps.trainers.urls")),
    path("programs/", include("apps.programs.urls")),
    path("enquiries/", include("apps.enquiries.urls")),
    path("tours/", include("apps.tours.urls")),
    path("training/", include("apps.training.urls")),
    path("staff/", include("apps.administration.urls")),
    path("exercises/", include("apps.exercises.urls")),
    path("workouts/", include("apps.workouts.urls")),
    path("classes/", include("apps.classes.urls")),
    path("billing/", include("apps.billing.urls")),
    path("razorpay-demo/", include("apps.razorpay_demo.urls")),
    path("attendance/", include("apps.attendance.urls")),
    path("nutrition/", include("apps.nutrition.urls")),
    path("progress/", include("apps.progress.urls")),
    path("assessments/", include("apps.assessments.urls")),
    path("community/", include("apps.community.urls")),
    path("store/", include("apps.store.urls")),
    path("blog/", include("apps.blog.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("tools/", include("apps.tools.urls")),
]

handler403 = "apps.core.views.custom_403"
handler404 = "apps.core.views.custom_404"
handler500 = "apps.core.views.custom_500"

if settings.FILES_IN_DATABASE:
    urlpatterns += [path("media/<path:path>", stored_media_view)]
elif settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
