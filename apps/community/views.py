from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import (
    CreateView,
    DetailView,
    ListView,
    TemplateView,
    View,
)

from apps.core.mixins import (
    HTMXTemplateMixin,
    MemberRequiredMixin,
    RoleRequiredMixin,
)
from apps.core.utils import delete_file_later
from apps.members.models import MemberProfile

from . import services
from .forms import BuddyRequestForm, CommentForm, LeaderboardFilterForm, PostForm
from .models import Badge, BuddyRequest, ChallengeParticipant, MemberBadge

BOARD_SIZE = 20


class PosterRequiredMixin(RoleRequiredMixin):
    """Members and trainers post, comment and give high-fives; staff moderate."""

    allowed_roles = ("MEMBER", "TRAINER")


def can_post(user) -> bool:
    return user.role in PosterRequiredMixin.allowed_roles


# Feed


class FeedView(LoginRequiredMixin, HTMXTemplateMixin, ListView):
    template_name = "community/feed.html"
    partial_template_name = "community/_posts.html"
    context_object_name = "posts"
    paginate_by = 12

    def get_queryset(self):
        return services.feed(self.request.user)

    def get_context_data(self, **kwargs):
        user = self.request.user
        context = super().get_context_data(can_post=can_post(user), **kwargs)
        for post in context["posts"]:
            post.can_delete = services.can_delete_post(user, post)
        return context


class PostCreateView(PosterRequiredMixin, CreateView):
    form_class = PostForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("community:feed")
    extra_context = {
        "page_title": "Share a post",
        "page_text": "Other members see your first name and the first letter of your "
        "last name.",
        "submit_label": "Share post",
        "cancel_url": reverse_lazy("community:feed"),
    }

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_initial(self):
        return {"workout_session": self.request.GET.get("workout")}

    def form_valid(self, form):
        form.instance.author = self.request.user
        messages.success(self.request, "Your post is in the feed.")
        return super().form_valid(form)


class PostDeleteView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        post = get_object_or_404(services.visible_posts(request.user), pk=pk)
        if not services.can_delete_post(request.user, post):
            raise Http404("You cannot delete this post.")
        post.delete()
        delete_file_later(post.image.storage, post.image.name)
        messages.success(request, "The post is deleted.")
        return redirect("community:feed")


class HighFiveView(PosterRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        post = get_object_or_404(services.visible_posts(request.user), pk=pk)
        post.cheered = services.toggle_high_five(post, request.user)
        if not request.headers.get("HX-Request"):
            return redirect("community:feed")
        post.cheers = post.high_five_count()
        return render(
            request, "community/_high_five.html", {"post": post, "can_post": True}
        )


class CommentCreateView(PosterRequiredMixin, CreateView):
    """Answers HTMX with the comment block of the post, others with a plain page."""

    form_class = CommentForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("community:feed")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and can_post(request.user):
            self.parent = get_object_or_404(
                services.visible_posts(request.user).select_related("author"),
                pk=kwargs["pk"],
            )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            page_title="Comment on a post",
            page_text=f"Post by {services.public_name(self.parent.author)}.",
            submit_label="Send comment",
            cancel_url=self.success_url,
            **kwargs,
        )

    def comment_block(self, form=None):
        self.parent.comment_error = form.errors["text"][0] if form else ""
        self.parent.comment_text = form["text"].value() if form else ""
        return render(
            self.request,
            "community/_comments.html",
            {
                "post": self.parent,
                "comments": self.parent.comments.select_related("author"),
                "can_post": True,
                "is_open": True,
            },
        )

    def form_valid(self, form):
        form.instance.author = self.request.user
        form.instance.post = self.parent
        response = super().form_valid(form)
        services.tell_author(self.object)
        if self.request.headers.get("HX-Request"):
            return self.comment_block()
        messages.success(self.request, "Your comment is sent.")
        return response

    def form_invalid(self, form):
        if self.request.headers.get("HX-Request"):
            return self.comment_block(form)
        return super().form_invalid(form)


# Challenges


class ChallengeListView(LoginRequiredMixin, ListView):
    template_name = "community/challenge_list.html"
    context_object_name = "challenges"
    paginate_by = 12
    states = {"live": "Live now", "upcoming": "Starting soon", "ended": "Ended"}

    def state(self) -> str:
        state = self.request.GET.get("state")
        return state if state in self.states else "live"

    def get_queryset(self):
        today, user = timezone.localdate(), self.request.user
        queryset = services.visible_challenges(user).annotate(
            entries=Count("participants")
        )
        if user.role == "MEMBER":
            queryset = queryset.annotate(
                joined=Exists(
                    ChallengeParticipant.objects.filter(
                        challenge=OuterRef("pk"), member=user.member_profile
                    )
                )
            )
        state = self.state()
        if state == "upcoming":
            return queryset.filter(start_date__gt=today).order_by("start_date", "pk")
        if state == "ended":
            return queryset.filter(end_date__lt=today).order_by("-end_date", "pk")
        return queryset.filter(start_date__lte=today, end_date__gte=today).order_by(
            "end_date", "pk"
        )

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            state=self.state(), states=self.states.items(), **kwargs
        )


class ChallengeDetailView(LoginRequiredMixin, HTMXTemplateMixin, DetailView):
    template_name = "community/challenge_detail.html"
    partial_template_name = "community/_challenge_board.html"
    context_object_name = "challenge"

    def get_queryset(self):
        return services.visible_challenges(self.request.user)

    def get_context_data(self, **kwargs):
        user, challenge = self.request.user, self.object
        board = challenge.leaderboard().filter(member__user__is_active=True)
        entries = list(board[:BOARD_SIZE])
        own = None
        if user.role == "MEMBER":
            own = board.filter(member=user.member_profile).first()
        if own:
            own.rank = board.filter(score__gt=own.score).count() + 1
        today = timezone.localdate()
        return super().get_context_data(
            entries=entries,
            total=board.count(),
            board_size=BOARD_SIZE,
            own=own,
            has_ended=challenge.end_date < today,
            has_started=challenge.start_date <= today,
            can_join=user.role == "MEMBER"
            and own is None
            and challenge.end_date >= today,
            **kwargs,
        )


class JoinChallengeView(MemberRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, slug):
        challenge = get_object_or_404(
            services.visible_challenges(request.user), slug=slug
        )
        if challenge.end_date < timezone.localdate():
            messages.error(request, "This challenge has ended.")
        elif services.join_challenge(challenge, request.user.member_profile):
            messages.success(request, f"You are in: {challenge.title}.")
            return redirect(f"{challenge.get_absolute_url()}?joined=1")
        else:
            messages.info(request, "You already take part in this challenge.")
        return redirect(challenge.get_absolute_url())


# Leaderboard and badges


class LeaderboardView(LoginRequiredMixin, HTMXTemplateMixin, TemplateView):
    template_name = "community/leaderboard.html"
    partial_template_name = "community/_leaderboard.html"

    def get_context_data(self, **kwargs):
        defaults = {"metric": "workouts", "period": "month"}
        form = LeaderboardFilterForm({**defaults, **self.request.GET.dict()})
        filters = form.cleaned_data if form.is_valid() else defaults
        board = services.leaderboard(**filters)
        page = Paginator(board, 12).get_page(self.request.GET.get("page"))
        for number, member in enumerate(page, page.start_index()):
            member.rank = number
        user = self.request.user
        own = None
        if user.role == "MEMBER":
            own = services.rank_in(board, user.member_profile)
        return super().get_context_data(
            form=form,
            page_obj=page,
            own=own,
            metric=services.METRICS[filters["metric"]],
            unit=services.METRIC_UNITS[filters["metric"]],
            **kwargs,
        )


class BadgeListView(MemberRequiredMixin, ListView):
    """Every badge: the earned ones first, the others with how far the member is."""

    template_name = "community/badge_list.html"
    context_object_name = "badges"

    def get_queryset(self):
        won = MemberBadge.objects.filter(
            badge=OuterRef("pk"), member=self.request.user.member_profile
        )
        return Badge.objects.annotate(
            awarded_at=Subquery(won.values("awarded_at")[:1])
        ).order_by("points", "name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        progress = services.badge_progress(self.request.user.member_profile)
        badges = list(context["badges"])
        for badge in badges:
            badge.progress = progress[badge.pk]
        context["earned"] = [badge for badge in badges if badge.awarded_at]
        context["locked"] = [badge for badge in badges if not badge.awarded_at]
        context["points"] = sum(badge.points for badge in context["earned"])
        return context


# Gym buddies


class BuddyFinderView(MemberRequiredMixin, ListView):
    template_name = "community/buddy_finder.html"
    context_object_name = "matches"
    paginate_by = 12

    def get_queryset(self):
        return services.match_gym_buddies(self.request.user.member_profile)

    def get_context_data(self, **kwargs):
        member = self.request.user.member_profile
        requests = BuddyRequest.objects.select_related(
            "from_member__user", "to_member__user"
        )
        accepted = [
            item.to_member if item.from_member_id == member.pk else item.from_member
            for item in requests.filter(
                Q(from_member=member) | Q(to_member=member), status="ACCEPTED"
            )
        ]
        return super().get_context_data(
            member=member,
            own_hour=services.usual_hours([member.pk]).get(member.pk),
            buddies=accepted,
            received=requests.filter(to_member=member, status="PENDING"),
            sent=requests.filter(from_member=member).exclude(status="ACCEPTED"),
            **kwargs,
        )


class BuddyRequestView(MemberRequiredMixin, CreateView):
    """Asks a matching member, or answers the request that member sent."""

    form_class = BuddyRequestForm
    template_name = "components/form_page.html"
    success_url = reverse_lazy("community:buddies")

    def post(self, request, *args, **kwargs):
        answer = request.POST.get("answer")
        if answer is None:
            return super().post(request, *args, **kwargs)
        buddy_request = get_object_or_404(
            BuddyRequest.objects.select_related("from_member__user", "to_member__user"),
            from_member=self.kwargs["pk"],
            to_member=request.user.member_profile,
            status=BuddyRequest.Status.PENDING,
        )
        accept = answer == "accept"
        services.answer_buddy_request(buddy_request, accept)
        name = services.public_name(buddy_request.from_member.user)
        if accept:
            messages.success(request, f"You and {name} are gym buddies now.")
        else:
            messages.info(request, "The request is declined.")
        return redirect("community:buddies")

    def get_receiver(self) -> MemberProfile:
        """Only members of the same branch with the same goal can be asked."""
        member = self.request.user.member_profile
        return get_object_or_404(
            MemberProfile.objects.select_related("user").filter(
                branch__isnull=False,
                branch=member.branch_id,
                goal=member.goal,
                user__is_active=True,
                user__role="MEMBER",
            ),
            pk=self.kwargs["pk"],
        )

    def get_form_kwargs(self):
        receiver = self.get_receiver()
        return {
            **super().get_form_kwargs(),
            "instance": BuddyRequest(
                from_member=self.request.user.member_profile, to_member=receiver
            ),
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        name = services.public_name(context["form"].instance.to_member.user)
        return {
            **context,
            "page_title": "Ask a gym buddy",
            "page_text": f"{name} gets your message. If they say yes, you can see "
            "each other's phone number.",
            "submit_label": f"Ask {name}",
            "cancel_url": reverse("community:buddies"),
        }

    def form_valid(self, form):
        self.object = services.send_buddy_request(form.save(commit=False))
        name = services.public_name(self.object.to_member.user)
        messages.success(self.request, f"Your request is sent to {name}.")
        return redirect(self.success_url)
