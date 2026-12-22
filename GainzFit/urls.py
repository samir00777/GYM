from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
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

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
