"""Fitness tests, posture and rehab: business logic."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.urls import reverse
from django.utils import timezone

# Muscles that share a joint. An injury in one also rests the others.
LINKED_MUSCLES = {
    "quads": ("hamstrings", "glutes", "hip-flexors"),
    "hamstrings": ("glutes", "lower-back"),
    "glutes": ("hamstrings", "lower-back"),
    "lower-back": ("hamstrings", "glutes"),
    "upper-back": ("lats", "shoulders"),
    "lats": ("upper-back",),
    "shoulders": ("chest", "upper-back"),
    "chest": ("shoulders", "triceps"),
    "triceps": ("chest", "shoulders"),
    "biceps": ("forearms", "lats"),
    "forearms": ("biceps",),
    "core": ("lower-back",),
    "neck": ("upper-back",),
    "hip-flexors": ("quads", "inner-thighs"),
    "inner-thighs": ("hip-flexors", "hamstrings"),
    "calves": ("shins",),
    "shins": ("calves",),
}
FULL_BODY = "full-body"


def muscles_to_avoid(member) -> set[int]:
    """MuscleGroup ids a member should not load while injured.

    Every active injury counts, widened to the muscles that share its joint, plus
    full-body moves, which load everything. Empty when nothing is injured.
    """
    from apps.exercises.models import MuscleGroup

    injured = dict(
        member.injuries.filter(is_active=True).values_list(
            "muscle_group__slug", "muscle_group_id"
        )
    )
    if not injured:
        return set()
    linked = {FULL_BODY}
    for slug in injured:
        linked.update(LINKED_MUSCLES.get(slug, ()))
    return set(injured.values()) | set(
        MuscleGroup.objects.filter(slug__in=linked).values_list("pk", flat=True)
    )


# One entry per angle: label, what is fine, where it becomes marked, what it means and
# what helps. The limits are simple screening cut-offs, not clinical ones.
POSTURE_CHECKS = {
    "head_forward_deg": {
        "label": "Head position",
        "ok": 15,
        "marked": 25,
        "issue": "Your head sits in front of your shoulders.",
        "fine": "Your ears are close to being above your shoulders.",
        "advice": [
            "Chin tucks: 2 sets of 10, hold each for 3 seconds",
            "Wall angels: 2 sets of 10",
            "Raise your screen to eye level and look up from it every 30 minutes",
        ],
    },
    "shoulder_tilt_deg": {
        "label": "Shoulder level",
        "ok": 5,
        "marked": 10,
        "issue": "One shoulder sits higher than the other.",
        "fine": "Your shoulders are close to level.",
        "advice": [
            "Single-arm rows: 2 sets of 12 each side, same weight on both sides",
            "Doorway chest stretch: 30 seconds each side, twice",
            "Swap the shoulder you carry your bag on",
        ],
    },
    "pelvic_tilt_deg": {
        "label": "Hip position",
        "ok": 6,
        "marked": 12,
        "issue": "Your hips are not in line with your shoulders and knees.",
        "fine": "Your shoulders, hips and knees are close to one line.",
        "advice": [
            "Glute bridges: 2 sets of 12, pause for 2 seconds at the top",
            "Half-kneeling hip flexor stretch: 30 seconds each side, twice",
            "Dead bugs: 2 sets of 8 each side, slow",
        ],
    },
    "knee_valgus_deg": {
        "label": "Knee line",
        "ok": 8,
        "marked": 15,
        "issue": "A knee is out of line with your hip and ankle.",
        "fine": "Your knees are close to being in line with your hips and ankles.",
        "advice": [
            "Side-lying clamshells: 2 sets of 15 each side",
            "Banded bodyweight squats: 2 sets of 10, knees over your toes",
            "Keep squats light until your knees stay in line",
        ],
    },
}


def analyse_posture_angles(angles: dict) -> list[dict]:
    """One finding per angle: field, label, degrees, level (ok, mild, marked), text."""
    findings = []
    for field, check in POSTURE_CHECKS.items():
        degrees = Decimal(str(angles[field]))
        size = abs(degrees)
        if size <= check["ok"]:
            level = "ok"
        elif size <= check["marked"]:
            level = "mild"
        else:
            level = "marked"
        findings.append(
            {
                "field": field,
                "label": check["label"],
                "degrees": float(degrees),
                "limit": check["ok"],
                "level": level,
                "text": check["fine"] if level == "ok" else check["issue"],
            }
        )
    return findings


def posture_recommendations(findings: list[dict]) -> str:
    """Exercises and habits for the findings outside the normal range, one per line."""
    issues = [finding for finding in findings if finding["level"] != "ok"]
    if not issues:
        return (
            "Nothing stood out. Keep moving through the day and check again in 6 weeks."
        )
    lines = [
        line for issue in issues for line in POSTURE_CHECKS[issue["field"]]["advice"]
    ]
    if any(issue["level"] == "marked" for issue in issues):
        lines.append(
            "One angle is well outside the usual range. Show this to your trainer, "
            "and see a physiotherapist if you have pain, numbness or tingling"
        )
    return "\n".join(lines)


def save_posture_check(assessment):
    """Fill in findings and advice from the four angles, then save."""
    assessment.findings = analyse_posture_angles(
        {field: getattr(assessment, field) for field in POSTURE_CHECKS}
    )
    assessment.recommendations = posture_recommendations(assessment.findings)
    assessment.save()
    return assessment


def active_clients(trainer) -> QuerySet:
    """Members this trainer coaches at the moment."""
    from apps.members.models import MemberProfile

    return (
        MemberProfile.objects.filter(
            trainer_assignments__trainer=trainer, trainer_assignments__is_active=True
        )
        .select_related("user")
        .distinct()
        .order_by("user__first_name", "user__last_name", "pk")
    )


def members_visible_to(user) -> QuerySet:
    """Whose assessments a user may open: their own, or their active clients'."""
    from apps.members.models import MemberProfile

    if user.is_member():
        return MemberProfile.objects.filter(user=user)
    if user.is_trainer():
        return active_clients(user.trainer_profile)
    return MemberProfile.objects.none()


def has_active_trainer(member) -> bool:
    return member.trainer_assignments.filter(is_active=True).exists()


def can_clear_injury(user, injury) -> bool:
    """The member's trainer clears an injury; without a trainer the member does."""
    if not injury.is_active:
        return False
    if user.is_trainer():
        return active_clients(user.trainer_profile).filter(pk=injury.member_id).exists()
    return injury.member.user_id == user.pk and not has_active_trainer(injury.member)


@transaction.atomic
def clear_injury(injury, user) -> None:
    """Mark an injury as healed, so programs may load that muscle again."""
    from apps.administration.services import log_action
    from apps.notifications.services import notify

    if not can_clear_injury(user, injury):
        raise ValidationError("Your trainer clears this injury once it has healed.")
    injury.resolve(user)
    log_action("UPDATE", "InjuryRecord", injury.pk, {"is_active": [True, False]})
    if injury.member.user_id != user.pk:
        notify(
            injury.member.user,
            "Injury cleared",
            f"{user} cleared your {injury.muscle_group.name.lower()} injury. "
            "New programs can include that muscle again.",
            reverse("assessments:list"),
        )


def announce_assessment(member, title: str, message: str, link: str) -> None:
    """Tell a member that their trainer saved something for them."""
    from apps.notifications.services import notify

    notify(member.user, title, message, link)


def tell_trainers(member, title: str, message: str, link: str) -> None:
    """Notify every trainer who coaches this member at the moment."""
    from apps.notifications.services import notify

    for assignment in member.trainer_assignments.filter(is_active=True).select_related(
        "trainer__user"
    ):
        notify(assignment.trainer.user, title, message, link)


def announce_injury(injury) -> None:
    tell_trainers(
        injury.member,
        f"{injury.member.user} reported an injury",
        f"{injury.muscle_group}, pain {injury.pain_level}/10.",
        f"{reverse('assessments:rehab_create')}?injury={injury.pk}",
    )


@transaction.atomic
def record_pain(injury, pain_level: int, notes: str = "", day=None):
    """Save the pain check-in for a day; a second one that day replaces the first.

    The member's trainers hear about it when pain is high or rising.
    """
    from .models import PainCheckIn

    day = day or timezone.localdate()
    earlier = injury.pain_checkins.filter(date__lt=day).first()
    before = earlier.pain_level if earlier else injury.pain_level
    checkin = injury.pain_checkins.filter(date=day).first() or PainCheckIn(
        member=injury.member, injury=injury, date=day
    )
    checkin.pain_level, checkin.notes = pain_level, notes
    checkin.save()
    if pain_level >= 7 or pain_level > before:
        plan = injury.rehab_plans.first()
        tell_trainers(
            injury.member,
            f"{injury.member.user} reported pain {pain_level}/10",
            f"{injury.muscle_group}: it was {before}/10 before.",
            (
                reverse("assessments:rehab_detail", args=[plan.pk])
                if plan
                else reverse("assessments:list")
            ),
        )
    return checkin
