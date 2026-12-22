"""Trainer directory and profiles: views."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
)

from apps.core.mixins import (
    HTMXTemplateMixin,
    MemberRequiredMixin,
    TrainerRequiredMixin,
)

from . import services
from .forms import (
    AvailabilityForm,
    CertificationFormSet,
    TrainerFilterForm,
    TrainerProfileForm,
    TrainerReviewForm,
)


class TrainerListView(HTMXTemplateMixin, ListView):
    template_name = "trainers/trainer_list.html"
    partial_template_name = "trainers/_trainer_cards.html"
    context_object_name = "trainers"
    paginate_by = 12

    def get_queryset(self):
        self.filter_form = TrainerFilterForm(self.request.GET)
        return self.filter_form.filter_queryset(services.public_trainers())

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            filter_form=self.filter_form,
            is_filtered=any(
                self.request.GET.get(name) for name in self.filter_form.fields
            ),
            **kwargs,
        )


class TrainerDetailView(DetailView):
    template_name = "trainers/trainer_detail.html"
    context_object_name = "trainer"

    def get_queryset(self):
        return services.public_trainers()

    def get_context_data(self, **kwargs):
        from apps.classes.services import embed_url

        trainer, user = self.object, self.request.user
        member = (
            user.member_profile if user.is_authenticated and user.is_member() else None
        )
        return super().get_context_data(
            week=services.weekly_availability(trainer),
            packages=services.bookable_packages(trainer),
            certifications=trainer.certifications.all(),
            languages=[name.strip() for name in trainer.languages.split(",")],
            reviews=trainer.reviews.filter(is_approved=True).select_related(
                "member__user"
            )[:12],
            my_review=trainer.reviews.filter(member=member).first() if member else None,
            can_review=bool(member and services.has_trained_with(member, trainer)),
            intro_embed=embed_url(trainer.intro_video_url),
            **kwargs,
        )


class TrainerDashboardView(TrainerRequiredMixin, TemplateView):
    template_name = "trainers/dashboard.html"

    def get_context_data(self, **kwargs):
        trainer = self.request.user.trainer_profile
        return super().get_context_data(
            trainer=trainer, **services.build_dashboard(trainer), **kwargs
        )


class TrainerProfileUpdateView(TrainerRequiredMixin, UpdateView):
    form_class = TrainerProfileForm
    template_name = "trainers/profile_form.html"
    success_url = reverse_lazy("trainers:profile_edit")

    def get_object(self, queryset=None):
        return self.request.user.trainer_profile

    def get_context_data(self, **kwargs):
        kwargs.setdefault("certifications", CertificationFormSet(instance=self.object))
        return super().get_context_data(trainer=self.object, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        certifications = CertificationFormSet(
            request.POST, request.FILES, instance=self.object
        )
        if not (form.is_valid() and certifications.is_valid()):
            return self.render_to_response(
                self.get_context_data(form=form, certifications=certifications)
            )
        with transaction.atomic():
            form.save()
            certifications.save()
        messages.success(request, "Profile saved.")
        return redirect(self.success_url)


class AvailabilityManageView(TrainerRequiredMixin, FormView):
    """The trainer's weekly hours. A POST with "remove" deletes one slot."""

    form_class = AvailabilityForm
    template_name = "trainers/availability.html"
    success_url = reverse_lazy("trainers:availability")

    def get_initial(self):
        return {"branch": self.request.user.trainer_profile.branch_id}

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "trainer": self.request.user.trainer_profile,
        }

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            week=services.weekly_availability(self.request.user.trainer_profile),
            can_remove=True,
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        slot = request.POST.get("remove")
        if slot is None:
            return super().post(request, *args, **kwargs)
        get_object_or_404(
            request.user.trainer_profile.availability,
            pk=slot if slot.isdigit() else 0,
        ).delete()
        messages.success(request, "Hours removed. Sessions already booked stay booked.")
        return redirect(self.success_url)

    def form_valid(self, form):
        form.save()
        messages.success(self.request, "Hours added.")
        return super().form_valid(form)


class TrainerReviewCreateView(MemberRequiredMixin, CreateView):
    """One review per member and trainer; writing again changes the first one."""

    form_class = TrainerReviewForm
    template_name = "components/form_page.html"

    def dispatch(self, request, *args, **kwargs):
        self.trainer = get_object_or_404(
            services.public_trainers(), slug=self.kwargs["slug"]
        )
        user = request.user
        if (
            user.is_authenticated
            and user.is_member()
            and not services.has_trained_with(user.member_profile, self.trainer)
        ):
            raise PermissionDenied(
                "You can review a trainer after a completed session with them."
            )
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.trainer.reviews.filter(
            member=self.request.user.member_profile
        ).first()
        return kwargs

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            page_title=f"Review {self.trainer}",
            page_text="Tell other members how your sessions went.",
            submit_label="Save review",
            cancel_url=self.trainer.get_absolute_url(),
            **kwargs,
        )

    def form_valid(self, form):
        form.instance.trainer = self.trainer
        form.instance.member = self.request.user.member_profile
        messages.success(self.request, "Thank you. Your review is saved.")
        return super().form_valid(form)

    def get_success_url(self):
        return self.trainer.get_absolute_url() + "#reviews"
