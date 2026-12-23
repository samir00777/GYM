from datetime import timedelta

from django.utils import timezone

from apps.core.legal import Purpose, record_consent

from .models import FitnessGoal, HealthDeclaration

BODIES = [
    (163, 64, "BUILD_MUSCLE", "INTERMEDIATE"),
    (176, 81, "GAIN_STRENGTH", "INTERMEDIATE"),
    (158, 70, "LOSE_FAT", "BEGINNER"),
    (181, 92, "LOSE_FAT", "BEGINNER"),
    (167, 61, "GET_FIT", "INTERMEDIATE"),
    (172, 66, "BUILD_MUSCLE", "BEGINNER"),
    (160, 73, "LOSE_FAT", "BEGINNER"),
    (178, 85, "GAIN_STRENGTH", "ADVANCED"),
]


def load(ctx):
    today = timezone.localdate()
    ctx.members = []
    for number, (user, body) in enumerate(zip(ctx.member_users, BODIES, strict=True)):
        member = user.member_profile
        if member.height_cm is None:
            member.height_cm, member.weight_kg, member.goal, member.experience_level = (
                body
            )
            member.branch = user.home_branch
            member.emergency_name, member.emergency_phone = (
                "Family contact",
                "9876599999",
            )
            member.joined_on = today - timedelta(days=200 - number * 20)
            member.save()
        ctx.members.append(member)
    first = ctx.members[0]
    if not first.goals.exists():
        FitnessGoal.objects.create(
            member=first,
            goal_type="WEIGHT",
            start_value=68,
            current_value=64,
            target_value=60,
            unit="kg",
            target_date=today + timedelta(days=75),
        )
        FitnessGoal.objects.create(
            member=first,
            goal_type="LIFT",
            start_value=50,
            current_value=72,
            target_value=80,
            unit="kg squat",
            target_date=today + timedelta(days=60),
        )
    if not first.health_declarations.exists():
        HealthDeclaration.objects.create(
            member=first,
            answers={"consent_to_store": True},
            waiver_accepted=True,
            signed_name=str(first.user),
        )
    if not first.user.consents.exists():
        for purpose in (Purpose.TERMS, Purpose.PRIVACY, Purpose.HEALTH):
            record_consent(purpose, source="demo data", user=first.user)
