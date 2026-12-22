from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel


class Challenge(TimeStampedModel):
    class ChallengeType(models.TextChoices):
        ATTENDANCE = "ATTENDANCE", "Attendance"
        VOLUME = "VOLUME", "Volume lifted"
        STEPS = "STEPS", "Steps"
        WEIGHT_LOSS = "WEIGHT_LOSS", "Weight loss"

    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField()
    challenge_type = models.CharField(max_length=15, choices=ChallengeType.choices)
    metric = models.CharField(
        max_length=30, help_text="Unit on the leaderboard, e.g. visits"
    )
    branch = models.ForeignKey(
        "core.Branch",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="challenges",
    )
    start_date = models.DateField()
    end_date = models.DateField()
    prize = models.CharField(max_length=120, blank=True)
    cover = models.ImageField(upload_to="challenges/", blank=True)

    class Meta:
        ordering = ["end_date"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("community:challenge_detail", args=[self.slug])

    def is_live(self):
        return self.start_date <= timezone.localdate() <= self.end_date

    def leaderboard(self):
        return self.participants.select_related(
            "member__user", "member__branch"
        ).order_by("-score", "created_at")


class ChallengeParticipant(TimeStampedModel):
    challenge = models.ForeignKey(
        Challenge, on_delete=models.CASCADE, related_name="participants"
    )
    member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="challenge_entries",
    )
    score = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ["-score"]
        constraints = [
            models.UniqueConstraint(
                fields=["challenge", "member"], name="one_entry_per_challenge"
            )
        ]

    def __str__(self):
        return f"{self.member} in {self.challenge}"

    def update_score(self):
        """Work the score out again from what the member did between the two dates."""
        from django.db.models import F, Q, Sum

        kind, types = self.challenge.challenge_type, Challenge.ChallengeType
        period = (self.challenge.start_date, self.challenge.end_date)
        if kind == types.ATTENDANCE:
            score = (
                self.member.checkins.filter(checked_in_at__date__range=period)
                .values("checked_in_at__date")
                .distinct()
                .count()
            )
        elif kind == types.VOLUME:
            score = self.member.workout_sessions.filter(
                ended_at__isnull=False, started_at__date__range=period
            ).aggregate(
                total=Sum(
                    F("sets__weight_kg") * F("sets__reps"),
                    filter=~Q(sets__set_type="WARM_UP"),
                )
            )[
                "total"
            ]
        elif kind == types.STEPS:
            score = self.member.habits.filter(
                name__iexact="steps", logs__date__range=period
            ).aggregate(total=Sum("logs__value"))["total"]
        else:
            weights = list(
                self.member.measurements.filter(
                    date__range=period, weight_kg__isnull=False
                )
                .order_by("date")
                .values_list("weight_kg", flat=True)
            )
            score = max(0, weights[0] - weights[-1]) if weights else 0
        self.score = score or 0
        self.save(update_fields=["score", "updated_at"])


class Badge(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    description = models.CharField(max_length=200)
    icon = models.CharField(max_length=8)
    criteria_code = models.CharField(
        max_length=40,
        help_text="For example workouts:1, checkins:10, streak:7, bench:100",
    )
    points = models.PositiveSmallIntegerField(default=10)

    class Meta:
        ordering = ["points", "name"]

    def __str__(self):
        return self.name


class MemberBadge(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="badges"
    )
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name="awards")
    awarded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-awarded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "badge"], name="one_badge_per_member"
            )
        ]

    def __str__(self):
        return f"{self.badge} for {self.member}"


class Streak(TimeStampedModel):
    """Days in a row; up to two rest days in between keep it alive."""

    REST_DAYS_ALLOWED = 2

    member = models.OneToOneField(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="streak"
    )
    current = models.PositiveIntegerField(default=0)
    longest = models.PositiveIntegerField(default=0)
    last_active_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-current"]

    def __str__(self):
        return f"{self.member}: {self.current} days"

    def live_count(self):
        """Current streak, or 0 if too many days have passed."""
        if not self.last_active_date:
            return 0
        limit = timedelta(days=self.REST_DAYS_ALLOWED + 1)
        return (
            self.current if timezone.localdate() - self.last_active_date <= limit else 0
        )

    def register_activity(self, day=None):
        day = day or timezone.localdate()
        if self.last_active_date and day <= self.last_active_date:
            return
        gap = (day - self.last_active_date).days if self.last_active_date else None
        self.current = (
            self.current + 1 if gap and gap <= self.REST_DAYS_ALLOWED + 1 else 1
        )
        self.longest = max(self.longest, self.current)
        self.last_active_date = day
        self.save()


class Post(TimeStampedModel):
    class Visibility(models.TextChoices):
        EVERYONE = "EVERYONE", "All members"
        BRANCH = "BRANCH", "My branch"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts"
    )
    text = models.TextField(max_length=1000, blank=True)
    image = models.ImageField(upload_to="posts/", blank=True)
    workout_session = models.ForeignKey(
        "workouts.WorkoutSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posts",
    )
    visibility = models.CharField(
        max_length=10, choices=Visibility.choices, default=Visibility.EVERYONE
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.author}: {self.text[:40]}"

    def high_five_count(self):
        return self.high_fives.count()


class HighFive(TimeStampedModel):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="high_fives")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="high_fives"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["post", "user"], name="one_high_five_per_post"
            )
        ]

    def __str__(self):
        return f"{self.user} high-fived post {self.post_id}"


class Comment(TimeStampedModel):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="post_comments"
    )
    text = models.CharField(max_length=500)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author}: {self.text[:40]}"


class BuddyRequest(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting"
        ACCEPTED = "ACCEPTED", "Accepted"
        DECLINED = "DECLINED", "Declined"

    from_member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="buddy_requests_sent",
    )
    to_member = models.ForeignKey(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="buddy_requests_received",
    )
    message = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["from_member", "to_member"], name="one_buddy_request"
            )
        ]

    def __str__(self):
        return f"{self.from_member} to {self.to_member}"

    def accept(self):
        self.status = self.Status.ACCEPTED
        self.save(update_fields=["status", "updated_at"])
