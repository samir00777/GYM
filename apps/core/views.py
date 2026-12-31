import logging
import mimetypes
from datetime import timedelta
from hashlib import sha256
from pathlib import PurePosixPath

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.management import call_command
from django.db import connection, transaction
from django.db.models import Count, Q
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.translation import get_language
from django.views.decorators.cache import never_cache
from django.views.generic import DetailView, FormView, ListView, TemplateView, View

from apps.accounts.services import safe_next

from . import legal
from .art import art_name, facility_symbol
from .forms import ContactForm
from .mixins import HTMXTemplateMixin, RateLimitMixin, StaffRequiredMixin
from .models import (
    DAY_NAMES,
    FAQ,
    Amenity,
    Branch,
    CareerOpening,
    ContactMessage,
    LegalDocument,
    SiteSetting,
    Testimonial,
    new_contact_reference,
    private_storage,
)
from .photo_credits import PHOTOS
from .services import (
    notify_contact_message,
    thank_visitor,
    visible_contact_messages,
)
from .storage import DatabaseStorage

logger = logging.getLogger(__name__)

# Payments first: a membership that was paid must not end the same night.
DAILY_JOBS = [
    "reconcile_payments",
    "auto_checkout",
    "expire_subscriptions",
    "generate_class_sessions",
    "send_due_reminders",
]

WORKER_FILES = [
    "css/tokens.css",
    "css/main.css",
    "css/attendance.css",
    "js/main.js",
    "js/checkin-code.js",
    "vendor/bootstrap.min.css",
    "vendor/bootstrap.bundle.min.js",
    "vendor/htmx.min.js",
    "img/favicon.svg",
]


def branches_with_crowd():
    """Branches with the number of people inside, counted in one query."""
    return Branch.objects.annotate(
        inside=Count("checkins", filter=Q(checkins__checked_out_at__isnull=True))
    )


class HomeView(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        from apps.billing.models import MembershipPlan
        from apps.classes.models import ClassType
        from apps.members.models import MemberProfile
        from apps.programs.models import Program
        from apps.trainers.models import TrainerProfile

        context = super().get_context_data(**kwargs)
        trainers = TrainerProfile.objects.filter(user__is_active=True)
        plans = MembershipPlan.objects.filter(is_active=True, plan_type="REGULAR")
        shown = sorted(
            plans.order_by("-is_popular", "price")[:3], key=lambda p: p.price
        )
        context.update(
            stats={
                "members": MemberProfile.objects.filter(user__is_active=True).count(),
                "trainers": trainers.count(),
                "branches": Branch.objects.count(),
            },
            plans=shown,
            popular_plan=next((plan for plan in shown if plan.is_popular), None),
            programs=Program.objects.filter(is_published=True, generated_for=None)[:3],
            trainers=trainers.select_related("user", "branch").prefetch_related(
                "specializations"
            )[:6],
            class_types=ClassType.objects.all()[:7],
            stories=Testimonial.objects.filter(is_published=True)[:2],
            branches=Branch.objects.all()[:3],
        )
        return context


class AboutView(TemplateView):
    template_name = "core/about.html"
    extra_context = {"branch_count": Branch.objects.count}


class FacilityListView(ListView):
    """Every approved facility that at least one branch has."""

    template_name = "core/facilities.html"
    context_object_name = "facilities"

    def get_queryset(self):
        return (
            Amenity.objects.filter(is_published=True, branches__isnull=False)
            .distinct()
            .prefetch_related("branches")
        )

    def get_context_data(self, **kwargs):
        from apps.classes.models import FacilitySlot

        context = super().get_context_data(**kwargs)
        for facility in context["facilities"]:
            facility.symbol = facility_symbol(facility.name)
            facility.has_picture = bool(facility.photo or art_name(facility))
        # Photos first, so the page does not mix them with the plain symbols.
        context["facilities"] = sorted(
            context["facilities"], key=lambda item: not item.has_picture
        )
        context.update(
            example_photos=any(
                item.has_picture and not item.photo for item in context["facilities"]
            ),
            branches=Branch.objects.all(),
            has_slots=FacilitySlot.objects.filter(
                starts_at__gte=timezone.now()
            ).exists(),
        )
        return context


class CoachingView(TemplateView):
    """What coaching the gym sells now. A service without a package is not shown."""

    template_name = "core/coaching.html"

    def get_context_data(self, **kwargs):
        from apps.trainers.models import Specialization
        from apps.trainers.services import public_trainers
        from apps.training.models import PTPackage

        packages = PTPackage.objects.filter(is_active=True).order_by("price")
        trainers = public_trainers()
        return super().get_context_data(
            in_person=packages.filter(mode="IN_PERSON").first(),
            online=packages.filter(mode="ONLINE").first(),
            nutrition=packages.filter(includes_nutrition=True).first(),
            trainers=trainers[:6],
            topics=Specialization.objects.filter(trainers__in=trainers).distinct(),
            **kwargs,
        )


class PhotoCreditsView(TemplateView):
    """The licences of the free photos ask for the names of the photographers."""

    template_name = "core/photo_credits.html"
    extra_context = {"photos": PHOTOS}


class BranchListView(HTMXTemplateMixin, ListView):
    template_name = "core/branch_list.html"
    partial_template_name = "core/_branch_results.html"
    context_object_name = "branches"

    def get_queryset(self):
        queryset = branches_with_crowd().prefetch_related("amenities")
        search = self.request.GET.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(city__icontains=search)
                | Q(area__icontains=search)
                | Q(name__icontains=search)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for branch in context["branches"]:
            branch.crowd = min(100, round(branch.inside * 100 / branch.capacity))
        context["example_photos"] = any(not b.cover for b in context["branches"])
        context["search"] = self.request.GET.get("q", "")
        context["map_points"] = [
            {
                "name": branch.name,
                "area": f"{branch.area}, {branch.city}",
                "url": branch.get_absolute_url(),
                "lat": float(branch.latitude),
                "lng": float(branch.longitude),
            }
            for branch in context["branches"]
            if branch.latitude is not None and branch.longitude is not None
        ]
        return context


class BranchDetailView(DetailView):
    model = Branch
    template_name = "core/branch_detail.html"
    context_object_name = "branch"

    def get_context_data(self, **kwargs):
        from apps.classes.models import ClassSession
        from apps.trainers.models import TrainerProfile

        context = super().get_context_data(**kwargs)
        branch = self.object
        now = timezone.now()
        today = timezone.localdate().weekday()
        context.update(
            crowd=branch.occupancy_percent(),
            hours=[
                {
                    "day": name,
                    "hours": branch.opening_hours.get(str(day)),
                    "today": day == today,
                }
                for day, name in enumerate(DAY_NAMES)
            ],
            trainers=TrainerProfile.objects.filter(branch=branch, user__is_active=True)
            .select_related("user", "branch")
            .prefetch_related("specializations"),
            sessions=ClassSession.objects.filter(
                studio__branch=branch,
                is_cancelled=False,
                starts_at__gte=now,
                starts_at__lte=now + timedelta(days=3),
            ).select_related("class_type", "trainer__user")[:8],
            virtual_tours=branch.virtual_tours.all(),
            structured_data=self.structured_data(),
        )
        return context

    def structured_data(self):
        """schema.org details for search engines."""
        branch = self.object
        data = {
            "@context": "https://schema.org",
            "@type": "ExerciseGym",
            "name": f"{SiteSetting.load().gym_name} {branch.name}",
            "url": self.request.build_absolute_uri(branch.get_absolute_url()),
            "telephone": branch.phone,
            "address": {
                "@type": "PostalAddress",
                "streetAddress": branch.address,
                "addressLocality": branch.city,
                "addressCountry": "IN",
            },
            "openingHours": (
                "Mo-Su 00:00-23:59"
                if branch.is_24x7
                else [
                    f"{DAY_NAMES[int(day)][:2]} {hours[0]}-{hours[1]}"
                    for day, hours in branch.opening_hours.items()
                    if hours
                ]
            ),
        }
        if branch.latitude is not None and branch.longitude is not None:
            data["geo"] = {
                "@type": "GeoCoordinates",
                "latitude": float(branch.latitude),
                "longitude": float(branch.longitude),
            }
        return data


class ContactView(RateLimitMixin, FormView):
    rate_scope, rate_limit = "contact", 10
    template_name = "core/contact.html"
    form_class = ContactForm
    success_url = reverse_lazy("core:contact")

    def get_initial(self):
        """/contact/?topic=franchise&branch=3 opens the form with both chosen."""
        topic = self.request.GET.get("topic", "").upper()
        branch = self.request.GET.get("branch", "")
        initial = {"branch": branch if branch.isdecimal() else None}
        if topic in ContactMessage.Topic.values:
            initial["topic"] = topic
        if topic == "FRANCHISE":
            initial["message"] = (
                "I would like to know more about opening a franchise in "
            )
        return initial

    def form_valid(self, form):
        # A bot also gets a number, so it does not learn that it was found out.
        reference = new_contact_reference()
        if not form.cleaned_data["website"]:
            with transaction.atomic():
                message = form.save()
                notify_contact_message(message)
                thank_visitor(message)
            reference = message.reference
        self.request.session["contact_reference"] = reference
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        sent = ""
        if self.request.method == "GET" and "contact_reference" in self.request.session:
            sent = self.request.session.pop("contact_reference")
        return super().get_context_data(
            sent=sent, branches=Branch.objects.all(), **kwargs
        )


class ContactInboxView(StaffRequiredMixin, ListView):
    """Messages from the contact page: take one over, then mark it as answered."""

    template_name = "core/contact_inbox.html"
    context_object_name = "contact_messages"
    paginate_by = 12

    def get_queryset(self):
        done = self.request.GET.get("show") == "answered"
        found = visible_contact_messages(self.request.user).filter(is_resolved=done)
        return found.order_by("-created_at" if done else "created_at")

    def get_context_data(self, **kwargs):
        return super().get_context_data(show=self.request.GET.get("show", ""), **kwargs)

    def post(self, request):
        pk = request.POST.get("pk", "")
        message = get_object_or_404(
            visible_contact_messages(request.user), pk=pk if pk.isdecimal() else 0
        )
        action = request.POST.get("action")
        if action == "take":
            message.assigned_to = request.user
            messages.success(request, f"You answer {message.name}.")
        elif action == "answered":
            message.is_resolved, message.answered_at = True, timezone.now()
            message.assigned_to = message.assigned_to or request.user
            messages.success(request, f"{message.name} is marked as answered.")
        elif action == "open":
            message.is_resolved, message.answered_at = False, None
            messages.info(request, f"The message of {message.name} is open again.")
        else:
            return HttpResponseBadRequest("Unknown action.")
        message.save()
        return redirect("core:contact_inbox")


class FAQView(ListView):
    template_name = "core/faq.html"
    context_object_name = "faqs"

    def get_queryset(self):
        return FAQ.objects.order_by("category", "order", "id")


class CareersView(ListView):
    template_name = "core/careers.html"
    context_object_name = "openings"

    def get_queryset(self):
        return CareerOpening.objects.filter(is_open=True).select_related("branch")


class StoriesView(ListView):
    template_name = "core/stories.html"
    context_object_name = "stories"
    paginate_by = 12

    def get_queryset(self):
        return Testimonial.objects.filter(is_published=True)


class ProtectedMediaView(LoginRequiredMixin, View):
    """Serves a private file only to the people who may see it; anyone else gets a 404."""

    def get(self, request, path):
        rule = getattr(self, f"may_see_{PurePosixPath(path).parts[0]}", None)
        if rule is None or not rule(request.user, path):
            raise Http404
        storage = private_storage()
        try:
            file = storage.open(path)
        except (FileNotFoundError, IsADirectoryError, PermissionError) as error:
            raise Http404 from error
        content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        response = FileResponse(
            file,
            content_type=content_type,
            as_attachment=not content_type.startswith("image/"),
            filename=PurePosixPath(path).name,
        )
        response["Cache-Control"] = "private, no-store"
        return response

    def may_see_progress(self, user, path):
        """Progress photos: the member and their own trainer. Never staff."""
        from apps.progress.models import ProgressPhoto

        return ProgressPhoto.objects.filter(
            Q(member__user=user)
            | Q(
                member__trainer_assignments__trainer__user=user,
                member__trainer_assignments__is_active=True,
            ),
            image=path,
        ).exists()

    def may_see_certificates(self, user, path):
        from apps.trainers.models import Certification

        certificates = Certification.objects.filter(document=path)
        if user.role == "ADMIN":
            return certificates.exists()
        if user.role == "BRANCH_MANAGER" and user.home_branch_id:
            return certificates.filter(trainer__branch=user.home_branch_id).exists()
        return certificates.filter(trainer__user=user).exists()

    def may_see_messages(self, user, path):
        from apps.training.models import Message

        return Message.objects.filter(
            Q(sender=user) | Q(recipient=user), attachment=path
        ).exists()

    def may_see_reports(self, user, path):
        from apps.administration.models import ReportExport

        return ReportExport.objects.filter(requested_by=user, file=path).exists()


def stored_media_view(request, path):
    """Public uploads (covers, avatars) when they live in the database."""
    try:
        file = DatabaseStorage().open(path)
    except FileNotFoundError as error:
        raise Http404 from error
    content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    response = FileResponse(
        file,
        content_type=content_type,
        as_attachment=not content_type.startswith("image/"),
    )
    response["Cache-Control"] = "public, max-age=86400"
    return response


@never_cache
def daily_jobs_view(request):
    """The host opens this once a day with the secret. One failed job stops no other."""
    sent = request.headers.get("Authorization", "")
    if not settings.CRON_SECRET or not constant_time_compare(
        sent, f"Bearer {settings.CRON_SECRET}"
    ):
        raise Http404
    failed = []
    for job in DAILY_JOBS:
        try:
            call_command(job)
        except Exception:
            logger.exception("%s failed", job)
            failed.append(job)
    return JsonResponse({"failed": failed}, status=500 if failed else 200)


def custom_403(request, exception=None):
    return render(request, "403.html", {"reason": str(exception or "")}, status=403)


def custom_404(request, exception=None):
    return render(request, "404.html", status=404)


def custom_500(request):
    """Standalone page: the database or a context processor may be what broke."""
    from django.template.loader import get_template

    context = {"request_id": getattr(request, "id", "")}
    return HttpResponse(get_template("500.html").render(context), status=500)


@never_cache
def healthcheck(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


def manifest_view(request):
    name = SiteSetting.load().gym_name
    return JsonResponse(
        {
            "name": name,
            "short_name": name[:12],
            "description": "Your gym membership, classes and training in one place.",
            "start_url": reverse("accounts:dashboard"),
            "scope": "/",
            "display": "standalone",
            "background_color": "#0B0F14",
            "theme_color": "#0B0F14",
            "icons": [
                {
                    "src": static(f"img/icon-{size}.png"),
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                    "purpose": "any maskable",
                }
                for size in (192, 512)
            ],
        },
        content_type="application/manifest+json",
    )


def service_worker_view(request):
    """A new version of any design file gives the store on the phone a new name."""
    names = "".join(static(name) for name in WORKER_FILES)
    context = {
        "files": WORKER_FILES,
        "version": sha256(names.encode()).hexdigest()[:10],
    }
    response = render(
        request, "core/service-worker.js", context, content_type="text/javascript"
    )
    response["Cache-Control"] = "no-cache"
    return response


def offline_view(request):
    return render(request, "core/offline.html")


def robots_view(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /staff/",
        "Disallow: /private-media/",
        f"Sitemap: {request.build_absolute_uri(reverse('sitemap'))}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


class LegalDocumentView(TemplateView):
    """The current text, or an older version with ?version=1."""

    template_name = "core/legal.html"

    def get_context_data(self, **kwargs):
        kind = self.kwargs["kind"]
        document = LegalDocument.current(kind, get_language())
        if document is None:
            raise Http404("There is no such page.")
        published = LegalDocument.objects.filter(
            kind=kind, language=document.language, effective_from__isnull=False
        )
        version = self.request.GET.get("version", "")
        if version.isdecimal() and len(version) < 5:
            document = get_object_or_404(published, version=int(version))
        return super().get_context_data(
            document=document,
            html=legal.document_html(document),
            versions=published if published.count() > 1 else [],
            **kwargs,
        )


class LegalUpdateView(LoginRequiredMixin, TemplateView):
    """After the login, when terms or privacy changed in an important way."""

    template_name = "core/legal_update.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            documents=legal.changed_documents(self.request.user), **kwargs
        )

    def post(self, request):
        names = {kind: purpose for purpose, kind in legal.NEEDED.items()}
        if request.POST.get("action") == "agree":
            for document in legal.changed_documents(request.user):
                legal.record_consent(
                    names[document.kind], source="new version", request=request
                )
            messages.success(request, "Thank you.")
        return redirect(safe_next(request) or "accounts:dashboard")
