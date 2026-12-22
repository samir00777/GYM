from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import (
    Count,
    Exists,
    F,
    OuterRef,
    Prefetch,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, TruncDate
from django.urls import reverse
from django.utils import timezone

from .models import (
    Badge,
    BuddyRequest,
    Challenge,
    ChallengeParticipant,
    Comment,
    HighFive,
    MemberBadge,
    Post,
    Streak,
)

BUDDY_DAYS = 60
BUDDY_HOUR_GAP = 1
MODERATORS = ("BRANCH_MANAGER", "ADMIN")

# The first word of a badge's criteria_code, for the lifts, and the exercise it means.
BADGE_LIFTS = {
    "bench": "bench press",
    "squat": "squat",
    "deadlift": "deadlift",
}

AGE_GROUPS = {
    "18-24": (18, 24),
    "25-34": (25, 34),
    "35-44": (35, 44),
    "45-54": (45, 54),
    "55+": (55, 120),
}
METRICS = {
    "workouts": "Workouts finished",
    "volume": "Kilos lifted",
    "visits": "Gym visits",
}
METRIC_UNITS = {"workouts": "workouts", "volume": "kg", "visits": "visits"}
PERIODS = {
    "week": "This week",
    "month": "This month",
    "year": "This year",
    "all": "All time",
}


def public_name(user) -> str:
    """First name and last initial: "Asha S."."""
    first, last = user.first_name.strip(), user.last_name.strip()
    if not first:
        return "Member" if user.role == "MEMBER" else user.get_role_display()
    return f"{first} {last[0].upper()}." if last else first


def branch_id_of(user) -> int | None:
    """The branch a person belongs to, wherever their role keeps it."""
    if user.role == "MEMBER":
        return user.member_profile.branch_id
    if user.role == "TRAINER":
        return user.trainer_profile.branch_id
    return user.home_branch_id


# Streaks and badges


@transaction.atomic
def update_streak(member, day: date | None = None) -> Streak:
    """Count a day of training. The same day twice, or an older day, changes nothing."""
    streak, _ = Streak.objects.select_for_update().get_or_create(member=member)
    streak.register_activity(day)
    return streak


class BadgeMetrics:
    """How far a member is, per kind of badge. Each number is counted once."""

    def __init__(self, member):
        self.member = member
        self._values: dict[str, Decimal | int] = {}

    def value(self, kind: str) -> Decimal | int | None:
        """None for a kind of badge that does not exist."""
        if kind not in self._values:
            if kind in BADGE_LIFTS:
                self._values[kind] = self._best_lift(BADGE_LIFTS[kind])
            else:
                count = getattr(self, f"_count_{kind}", None)
                if count is None:
                    return None
                self._values[kind] = count()
        return self._values[kind]

    def _finished_sets(self):
        from apps.workouts.models import SetLog

        return SetLog.objects.filter(
            session__member=self.member, session__ended_at__isnull=False
        ).exclude(set_type="WARM_UP")

    def _best_lift(self, exercise: str):
        return (
            self._finished_sets()
            .filter(exercise__name__icontains=exercise)
            .order_by("-weight_kg")
            .values_list("weight_kg", flat=True)
            .first()
            or 0
        )

    def _count_workouts(self) -> int:
        return self.member.workout_sessions.filter(ended_at__isnull=False).count()

    def _count_checkins(self) -> int:
        return self.member.checkins.count()

    def _count_streak(self) -> int:
        streak = Streak.objects.filter(member=self.member).first()
        return streak.longest if streak else 0

    def _count_records(self) -> int:
        return self.member.personal_records.count()

    def _count_volume(self):
        total = self._finished_sets().aggregate(total=Sum(F("weight_kg") * F("reps")))
        return total["total"] or 0

    def _count_challenges(self) -> int:
        return self.member.challenge_entries.count()


def split_criteria(code: str) -> tuple[str, Decimal]:
    """ "bench:100" -> ("bench", 100). A code without a number asks for 1."""
    kind, _, number = code.partition(":")
    return kind.strip(), Decimal(number) if number.strip().isdecimal() else Decimal(1)


def award_badges(member) -> list[Badge]:
    """Give the member every badge they have earned. Returns the new ones."""
    from apps.notifications.services import notify

    metrics = BadgeMetrics(member)
    new = []
    for badge in Badge.objects.exclude(awards__member=member):
        kind, target = split_criteria(badge.criteria_code)
        value = metrics.value(kind)
        if value is None or value < target:
            continue
        _, created = MemberBadge.objects.get_or_create(member=member, badge=badge)
        if created:
            new.append(badge)
            notify(
                member.user,
                f"New badge: {badge.name}",
                badge.description,
                reverse("community:badges"),
                "COMMUNITY",
            )
    return new


def badge_progress(member) -> dict[int, dict]:
    """Per badge id: what the member has, what the badge asks, and the percent."""
    metrics, progress = BadgeMetrics(member), {}
    for badge in Badge.objects.all():
        kind, target = split_criteria(badge.criteria_code)
        value = metrics.value(kind) or 0
        progress[badge.pk] = {
            "value": min(value, target),
            "target": target,
            "percent": min(100, int(value * 100 / target)) if target else 100,
        }
    return progress


# Challenges


def visible_challenges(user) -> QuerySet:
    """Challenges for every branch, and those of the person's own branch."""
    if user.role == "ADMIN":
        return Challenge.objects.select_related("branch")
    return Challenge.objects.select_related("branch").filter(
        Q(branch__isnull=True) | Q(branch=branch_id_of(user))
    )


def recalculate_challenge_scores(member=None) -> int:
    """Work out the scores of the challenges that run now. Returns how many entries."""
    today = timezone.localdate()
    entries = ChallengeParticipant.objects.filter(
        challenge__start_date__lte=today, challenge__end_date__gte=today
    ).select_related("challenge", "member")
    if member is not None:
        entries = entries.filter(member=member)
    count = 0
    for entry in entries:
        entry.update_score()
        count += 1
    return count


def join_challenge(challenge: Challenge, member) -> bool:
    """Take part from now on. What the member did since the start counts too.

    Returns False if they already take part.
    """
    entry, created = ChallengeParticipant.objects.get_or_create(
        challenge=challenge, member=member
    )
    if created:
        entry.update_score()
        award_badges(member)
    return created


# Leaderboard


def _years_ago(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def period_start(period: str) -> date | None:
    today = timezone.localdate()
    return {
        "week": today - timedelta(days=today.weekday()),
        "month": today.replace(day=1),
        "year": today.replace(month=1, day=1),
    }.get(period)


def leaderboard(
    metric: str,
    period: str = "month",
    *,
    branch=None,
    gender: str = "",
    age_group: str = "",
) -> QuerySet:
    """Members with a score above zero, best first. The score is in .value."""
    from apps.members.models import MemberProfile

    since = period_start(period)
    if metric == "visits":
        during = Q(checkins__checked_in_at__date__gte=since) if since else Q()
        value = Count(
            TruncDate("checkins__checked_in_at"),
            filter=Q(checkins__isnull=False) & during,
            distinct=True,
        )
    else:
        done = Q(workout_sessions__ended_at__isnull=False)
        if since:
            done &= Q(workout_sessions__started_at__date__gte=since)
        if metric == "volume":
            sets = "workout_sessions__sets__"
            value = Sum(
                F(f"{sets}weight_kg") * F(f"{sets}reps"),
                filter=done & ~Q(**{f"{sets}set_type": "WARM_UP"}),
            )
        else:
            value = Count("workout_sessions", filter=done)
    members = MemberProfile.objects.filter(user__is_active=True)
    if branch:
        members = members.filter(branch=branch)
    if gender:
        members = members.filter(user__gender=gender)
    if age_group in AGE_GROUPS:
        youngest, oldest = AGE_GROUPS[age_group]
        today = timezone.localdate()
        members = members.filter(
            user__date_of_birth__lte=_years_ago(today, youngest),
            user__date_of_birth__gt=_years_ago(today, oldest + 1),
        )
    return (
        members.annotate(value=value)
        .filter(value__gt=0)
        .select_related("user", "branch")
        .order_by("-value", "pk")
    )


def rank_in(board: QuerySet, member) -> dict | None:
    """The member's own place on a leaderboard, or None if they are not on it."""
    own = board.filter(pk=member.pk).first()
    if own is None:
        return None
    ahead = board.filter(
        Q(value__gt=own.value) | Q(value=own.value, pk__lt=own.pk)
    ).count()
    return {"rank": ahead + 1, "value": own.value}


# Feed


def visible_posts(user) -> QuerySet:
    """Posts for everyone, the person's own, and those of their branch."""
    if user.role == "ADMIN":
        return Post.objects.all()
    allowed = Q(visibility="EVERYONE") | Q(author=user)
    branch_id = branch_id_of(user)
    if branch_id:
        allowed |= Q(author__role="MEMBER", author__member_profile__branch=branch_id)
        allowed |= Q(author__role="TRAINER", author__trainer_profile__branch=branch_id)
    return Post.objects.filter(allowed)


def feed(user) -> QuerySet:
    """Visible posts with everything one card of the feed needs."""
    from apps.workouts.models import SetLog

    volume = (
        SetLog.objects.filter(session=OuterRef("workout_session"))
        .exclude(set_type="WARM_UP")
        .order_by()
        .values("session")
        .annotate(total=Sum(F("weight_kg") * F("reps")))
        .values("total")
    )
    return (
        visible_posts(user)
        .filter(author__is_active=True)
        .select_related(
            "author__member_profile", "author__trainer_profile", "workout_session"
        )
        .prefetch_related(
            Prefetch("comments", Comment.objects.select_related("author"))
        )
        .annotate(
            cheers=Count("high_fives", distinct=True),
            cheered=Exists(HighFive.objects.filter(post=OuterRef("pk"), user=user)),
            volume=Coalesce(Subquery(volume), Value(Decimal(0))),
        )
        .order_by("-created_at", "-pk")
    )


def can_delete_post(user, post: Post) -> bool:
    """Authors, the manager of the author's branch, and admins."""
    if post.author_id == user.pk or user.role == "ADMIN":
        return True
    return (
        user.role == "BRANCH_MANAGER"
        and user.home_branch_id is not None
        and branch_id_of(post.author) == user.home_branch_id
    )


def toggle_high_five(post: Post, user) -> bool:
    """Give a high-five, or take it back. Returns True when it is given."""
    high_five, created = HighFive.objects.get_or_create(post=post, user=user)
    if not created:
        high_five.delete()
    return created


def tell_author(comment: Comment) -> None:
    from apps.notifications.services import notify

    if comment.author_id != comment.post.author_id:
        notify(
            comment.post.author,
            f"{public_name(comment.author)} commented on your post",
            comment.text,
            reverse("community:feed"),
            "COMMUNITY",
        )


# Gym buddies


def usual_hours(member_ids) -> dict[int, int]:
    """The hour each member most often starts, from recent check-ins and workouts."""
    from apps.attendance.models import CheckIn
    from apps.workouts.models import WorkoutSession

    since = timezone.now() - timedelta(days=BUDDY_DAYS)
    hours: dict[int, Counter] = defaultdict(Counter)
    moments = [
        *CheckIn.objects.filter(
            member__in=member_ids, checked_in_at__gte=since
        ).values_list("member", "checked_in_at"),
        *WorkoutSession.objects.filter(
            member__in=member_ids, started_at__gte=since
        ).values_list("member", "started_at"),
    ]
    for member_id, moment in moments:
        hours[member_id][timezone.localtime(moment).hour] += 1
    return {
        member_id: min(counts, key=lambda hour: (-counts[hour], hour))
        for member_id, counts in hours.items()
    }


def match_gym_buddies(member) -> list:
    """Members with the same branch, goal and usual hour, closest hour first.

    Each match carries .usual_hour. While the member's own hour is unknown, branch and
    goal decide alone. People already asked, or who asked, are left out.
    """
    from apps.members.models import MemberProfile

    if not member.branch_id:
        return []
    known = BuddyRequest.objects.filter(Q(from_member=member) | Q(to_member=member))
    asked = {
        pk for pair in known.values_list("from_member", "to_member") for pk in pair
    }
    candidates = list(
        MemberProfile.objects.filter(
            branch=member.branch_id,
            goal=member.goal,
            user__is_active=True,
            user__role="MEMBER",
        )
        .exclude(pk__in=asked | {member.pk})
        .select_related("user", "branch")
    )
    hours = usual_hours([member.pk, *(person.pk for person in candidates)])
    own = hours.get(member.pk)
    matches = []
    for person in candidates:
        person.usual_hour = hours.get(person.pk)
        if own is None:
            person.hour_gap = 0
        elif person.usual_hour is None:
            continue
        else:
            gap = abs(person.usual_hour - own)
            person.hour_gap = min(gap, 24 - gap)
        if person.hour_gap <= BUDDY_HOUR_GAP:
            matches.append(person)
    return sorted(matches, key=lambda person: (person.hour_gap, person.pk))


def send_buddy_request(request: BuddyRequest) -> BuddyRequest:
    """Save a request and tell the other member."""
    from apps.notifications.services import notify

    request.save()
    notify(
        request.to_member.user,
        f"{public_name(request.from_member.user)} wants to train with you",
        request.message,
        reverse("community:buddies"),
        "COMMUNITY",
    )
    return request


def answer_buddy_request(request: BuddyRequest, accept: bool) -> None:
    """Accept or decline a request that is waiting. Only a yes is passed on."""
    from apps.notifications.services import notify

    if not accept:
        request.status = BuddyRequest.Status.DECLINED
        request.save(update_fields=["status", "updated_at"])
        return
    request.accept()
    notify(
        request.from_member.user,
        f"{public_name(request.to_member.user)} is your gym buddy now",
        "Open the buddy page to see how to reach each other.",
        reverse("community:buddies"),
        "COMMUNITY",
    )
