"""Demo data: badges, challenges, the feed and gym buddies."""

from datetime import timedelta
from random import Random

from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import Badge, BuddyRequest, Challenge, Comment, HighFive, Post, Streak
from .services import award_badges, join_challenge, recalculate_challenge_scores

BADGES = [
    ("First workout", "1", "You finished your first workout.", "workouts:1", 10),
    ("Ten workouts", "10", "You finished 10 workouts.", "workouts:10", 25),
    ("Fifty workouts", "50", "You finished 50 workouts.", "workouts:50", 100),
    ("Regular", "10x", "You checked in at the gym 10 times.", "checkins:10", 20),
    ("Seven in a row", "7d", "You kept a streak of 7 days.", "streak:7", 25),
    ("Thirty in a row", "30d", "You kept a streak of 30 days.", "streak:30", 100),
    ("Record breaker", "PR", "You set 5 personal records.", "records:5", 30),
    ("Team player", "VS", "You joined your first challenge.", "challenges:1", 10),
    ("Bench 60", "60", "You bench pressed 60 kg.", "bench:60", 40),
    ("Squat 100", "100", "You squatted 100 kg.", "squat:100", 60),
    ("100 tonnes", "100t", "You lifted 100,000 kg in total.", "volume:100000", 80),
]

# title, type, metric, starts in, ends in (days), prize, description
CHALLENGES = [
    (
        "100K KG Club",
        "VOLUME",
        "kg lifted",
        -20,
        10,
        "₹10,000 store credit",
        "Lift as many kilos as you can in 30 days. Every working set you log counts: "
        "weight times reps. Warm-up sets do not count.",
    ),
    (
        "21-Day Streak",
        "ATTENDANCE",
        "visits",
        -12,
        9,
        "One free month",
        "Come to the gym on as many days as you can in three weeks. Each day you check "
        "in counts once. Plan your rest days too.",
    ),
    (
        "10,000 steps a day",
        "STEPS",
        "steps",
        -6,
        24,
        "",
        "Log your steps every day as a habit. A walk after dinner is an easy start.",
    ),
    (
        "New Start",
        "WEIGHT_LOSS",
        "points",
        7,
        63,
        "",
        "Eight weeks of small, steady steps. Log your weight once a week. Nobody else "
        "sees your weight, only your score.",
    ),
]

# author (index in ctx.members, or "trainer"), days ago, text, visibility,
# members who gave a high five, comments as (member, text)
POSTS = [
    (
        1,
        9,
        "Deadlift day is my favourite day. Anyone else training legs on Fridays?",
        "EVERYONE",
        [0, 2, 4],
        [(2, "Fridays at seven, come and join us.")],
    ),
    (
        "trainer",
        6,
        "Reminder for everybody who squats this week: film one set from the side. You "
        "learn more from that than from another five kilos.",
        "EVERYONE",
        [0, 1, 3, 5],
        [(0, "Tried it today. My knees moved more than I thought."), (3, "Good tip.")],
    ),
    (
        3,
        4,
        "The new benches at our branch are great. Thank you to the team.",
        "BRANCH",
        [0, 1],
        [],
    ),
    (
        2,
        2,
        "First pull-up without a band. It took me five months.",
        "EVERYONE",
        [0, 1, 3, 4, 5],
        [(0, "Well done, that is a big one."), (1, "Five more by summer.")],
    ),
]


def _add_badges():
    for name, icon, description, code, points in BADGES:
        Badge.objects.get_or_create(
            name=name,
            defaults={
                "slug": name.lower().replace(" ", "-"),
                "icon": icon,
                "description": description,
                "criteria_code": code,
                "points": points,
            },
        )


def _rebuild_streak(member):
    """The history was added out of order, so count the active days again."""
    days = set(
        member.workout_sessions.filter(ended_at__isnull=False)
        .annotate(day=TruncDate("started_at"))
        .values_list("day", flat=True)
    ) | set(
        member.checkins.annotate(day=TruncDate("checked_in_at")).values_list(
            "day", flat=True
        )
    )
    streak, _ = Streak.objects.get_or_create(member=member)
    streak.current = streak.longest = 0
    streak.last_active_date = None
    for day in sorted(days):
        streak.register_activity(day)


def _add_challenges(ctx, rng):
    today = timezone.localdate()
    for title, kind, metric, start, end, prize, description in CHALLENGES:
        slug = title.lower().replace(" ", "-").replace(",", "")
        challenge, created = Challenge.objects.get_or_create(
            slug=slug,
            defaults={
                "title": title,
                "description": description,
                "challenge_type": kind,
                "metric": metric,
                "start_date": today + timedelta(days=start),
                "end_date": today + timedelta(days=end),
                "prize": prize,
            },
        )
        if created and start <= 0:
            others = rng.sample(ctx.members[1:], k=5)
            for member in [ctx.members[0], *others]:
                join_challenge(challenge, member)


def _add_posts(ctx):
    now = timezone.now()
    for author, days_ago, text, visibility, fans, comments in POSTS:
        user = (ctx.trainers[0] if author == "trainer" else ctx.members[author]).user
        if Post.objects.filter(author=user, text=text).exists():
            continue
        post = Post.objects.create(author=user, text=text, visibility=visibility)
        _fill(ctx, post, now - timedelta(days=days_ago), fans, comments)

    member = ctx.members[0]
    session = member.workout_sessions.filter(ended_at__isnull=False).first()
    if session and not member.user.posts.exists():
        post = Post.objects.create(
            author=member.user,
            text="Felt strong today. Eight weeks of writing everything down pays off.",
            workout_session=session,
        )
        moment = min(session.ended_at + timedelta(minutes=20), now)
        _fill(ctx, post, moment, [1, 2, 3], [(1, "Great work.")])


def _fill(ctx, post, moment, fans, comments):
    Post.objects.filter(pk=post.pk).update(created_at=moment)
    for number in fans:
        HighFive.objects.create(post=post, user=ctx.members[number].user)
    for number, text in comments:
        comment = Comment.objects.create(
            post=post, author=ctx.members[number].user, text=text
        )
        Comment.objects.filter(pk=comment.pk).update(
            created_at=min(moment + timedelta(hours=1 + number), timezone.now())
        )


def _add_buddies(ctx):
    asha, rahul, meera = ctx.members[:3]
    BuddyRequest.objects.get_or_create(
        from_member=asha,
        to_member=rahul,
        defaults={
            "message": "Shall we train together on weekday evenings?",
            "status": BuddyRequest.Status.ACCEPTED,
        },
    )
    BuddyRequest.objects.get_or_create(
        from_member=meera,
        to_member=asha,
        defaults={"message": "I am looking for someone to spot me on leg day."},
    )


def load(ctx):
    _add_badges()
    for member in ctx.members:
        _rebuild_streak(member)
    _add_challenges(ctx, Random(7))
    recalculate_challenge_scores()
    for member in ctx.members:
        award_badges(member)
    _add_posts(ctx)
    _add_buddies(ctx)
