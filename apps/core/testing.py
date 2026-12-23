"""Small helpers that every app's tests share."""

from datetime import timedelta
from itertools import count

from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Branch

PASSWORD = "Strong#Pass123"
_numbers = count(1)


def form_error(form, field="__all__") -> str:
    """The error texts of one field, or '' when it has none."""
    return " ".join(form.errors.get(field, []))


def make_branch(**fields):
    number = next(_numbers)
    defaults = {
        "name": f"Branch {number}",
        "slug": f"branch-{number}",
        "city": "Bengaluru",
        "area": "Indiranagar",
        "address": "100 Feet Road",
        "is_24x7": True,
        "capacity": 10,
    }
    return Branch.objects.create(**{**defaults, **fields})


def make_user(role="MEMBER", **fields):
    number = next(_numbers)
    defaults = {
        "email": f"user{number}@example.com",
        "first_name": f"User{number}",
        "is_email_verified": True,
    }
    return get_user_model().objects.create_user(
        password=PASSWORD, role=role, **{**defaults, **fields}
    )


def make_member(branch=None, **profile_fields):
    """A MemberProfile (made by the sign-up signal) with a home branch."""
    branch = branch or make_branch()
    member = make_user("MEMBER", home_branch=branch).member_profile
    member.branch = branch
    for name, value in profile_fields.items():
        setattr(member, name, value)
    member.save()
    return member


def make_trainer(branch=None, **profile_fields):
    """A TrainerProfile (made by the trainers signal) with a branch."""
    branch = branch or make_branch()
    trainer = make_user("TRAINER", home_branch=branch).trainer_profile
    trainer.branch = branch
    for name, value in profile_fields.items():
        setattr(trainer, name, value)
    trainer.save()
    return trainer


def make_plan(**fields):
    from apps.billing.models import MembershipPlan

    number = next(_numbers)
    defaults = {
        "name": f"Plan {number}",
        "slug": f"plan-{number}",
        "tier": "PRO",
        "duration_months": 12,
        "price": 12000,
        "access_scope": "ALL",
        "includes_classes": True,
        "freeze_days_allowed": 30,
    }
    return MembershipPlan.objects.create(**{**defaults, **fields})


def give_membership(member, plan=None, **fields):
    """An active subscription that started yesterday."""
    today = timezone.localdate()
    defaults = {
        "plan": plan or make_plan(),
        "branch": member.branch,
        "payer": member.user,
        "start_date": today - timedelta(days=1),
        "end_date": today + timedelta(days=300),
        "status": "ACTIVE",
    }
    return member.subscriptions.create(**{**defaults, **fields})
