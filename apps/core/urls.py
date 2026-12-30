from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("about/", views.AboutView.as_view(), name="about"),
    path("facilities/", views.FacilityListView.as_view(), name="facilities"),
    path("coaching/", views.CoachingView.as_view(), name="coaching"),
    path("photo-credits/", views.PhotoCreditsView.as_view(), name="photo_credits"),
    path("branches/", views.BranchListView.as_view(), name="branches"),
    path(
        "branches/<slug:slug>/", views.BranchDetailView.as_view(), name="branch_detail"
    ),
    path("contact/", views.ContactView.as_view(), name="contact"),
    path("staff/messages/", views.ContactInboxView.as_view(), name="contact_inbox"),
    path("faq/", views.FAQView.as_view(), name="faq"),
    path("legal/update/", views.LegalUpdateView.as_view(), name="legal_update"),
    path("legal/<slug:kind>/", views.LegalDocumentView.as_view(), name="legal"),
    path("careers/", views.CareersView.as_view(), name="careers"),
    path("stories/", views.StoriesView.as_view(), name="stories"),
    path(
        "private-media/<path:path>",
        views.ProtectedMediaView.as_view(),
        name="private_media",
    ),
    path("cron/daily/", views.daily_jobs_view, name="daily_jobs"),
    path("health/", views.healthcheck, name="healthcheck"),
    path("manifest.webmanifest", views.manifest_view, name="manifest"),
    path("service-worker.js", views.service_worker_view, name="service_worker"),
    path("offline/", views.offline_view, name="offline"),
    path("robots.txt", views.robots_view, name="robots"),
]
