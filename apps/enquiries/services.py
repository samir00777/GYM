"""Membership enquiries and trial passes: business logic."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Exists, F, Max, OuterRef, Q, QuerySet, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.core import ratelimit
from apps.core.models import Branch
from apps.core.utils import send_templated_email

from .models import Enquiry, FollowUp, TrialPass

# Many people share the address of one office or one gym, so that limit is high.
RATE_LIMIT = 30
RATE_WINDOW = timedelta(hours=1)
PHONE_LIMIT = 3
PHONE_WINDOW = timedelta(days=1)

# How far a lead has come. A lead never moves back by itself.
FUNNEL = [
    Enquiry.Status.NEW,
    Enquiry.Status.CONTACTED,
    Enquiry.Status.TOUR_BOOKED,
    Enquiry.Status.TRIAL,
]


def is_rate_limited(address: str | None, phone: str = "") -> bool:
    """True when this address or this phone number sent too many requests."""
    return bool(
        (address and ratelimit.is_blocked("lead-address", address))
        or (phone and ratelimit.is_blocked("lead-phone", phone))
    )


def count_request(address: str, phone: str) -> None:
    """Count one enquiry, trial pass or tour that a visitor sent."""
    hour, day = RATE_WINDOW.total_seconds(), PHONE_WINDOW.total_seconds()
    ratelimit.hit("lead-address", address, RATE_LIMIT, int(hour))
    ratelimit.hit("lead-phone", phone, PHONE_LIMIT, int(day))


def branch_from_param(value: str | None) -> Branch | None:
    """The branch named in a link, by slug or by number."""
    if not value:
        return None
    lookup = Q(slug=value)
    if value.isdigit():
        lookup |= Q(pk=int(value))
    return Branch.objects.filter(lookup).first()


def assign_round_robin(enquiry: Enquiry):
    """Give the enquiry to the front-desk person of its branch who has waited longest.

    Without front-desk staff it goes to a branch manager in the same way. Returns the
    user, or None when the branch has nobody.
    """
    from django.contrib.auth import get_user_model

    staff = get_user_model().objects.filter(
        is_active=True, home_branch=enquiry.branch_id
    )
    for role in ("FRONT_DESK", "BRANCH_MANAGER"):
        person = (
            staff.filter(role=role)
            .annotate(last_lead=Max("assigned_enquiries__pk"))
            .order_by(F("last_lead").asc(nulls_first=True), "pk")
            .first()
        )
        if person:
            enquiry.assigned_to = person
            enquiry.save(update_fields=["assigned_to", "updated_at"])
            return person
    return None


def notify_branch(enquiry: Enquiry) -> int:
    """Tell the assigned person and the branch managers. Returns how many were told."""
    from django.contrib.auth import get_user_model

    from apps.notifications.services import notify

    people = get_user_model().objects.filter(
        Q(pk=enquiry.assigned_to_id)
        | Q(role="BRANCH_MANAGER", home_branch=enquiry.branch_id),
        is_active=True,
    )
    for person in people:
        notify(
            person,
            f"New lead: {enquiry.name}",
            f"{enquiry.get_interest_display()}, {enquiry.branch}. Call {enquiry.phone}.",
            reverse("enquiries:lead_detail", args=[enquiry.pk]),
        )
    return len(people)


def register_enquiry(enquiry: Enquiry, *, by_user=None) -> Enquiry:
    """Save a new enquiry, hand it to someone and tell the branch.

    A front-desk person who writes down a walk-in keeps that lead.
    """
    with transaction.atomic():
        enquiry.save()
        if (
            by_user
            and by_user.role == "FRONT_DESK"
            and by_user.home_branch_id == enquiry.branch_id
        ):
            enquiry.assigned_to = by_user
            enquiry.save(update_fields=["assigned_to", "updated_at"])
            return enquiry
        assign_round_robin(enquiry)
        transaction.on_commit(lambda: notify_branch(enquiry))
    return enquiry


def thank_visitor(enquiry: Enquiry) -> None:
    """Confirm an enquiry by email. It repeats nothing that the visitor typed."""
    if enquiry.email:
        send_templated_email(
            "Thank you for your enquiry",
            "thank_you",
            {
                "what": "enquiry",
                "branch": enquiry.branch,
                "next_step": "Somebody from the team will call you.",
            },
            enquiry.email,
            branch=enquiry.branch,
        )


def advance(enquiry: Enquiry, status: str) -> None:
    """Move a lead forward to status; closed leads and later steps stay as they are."""
    if enquiry.status in FUNNEL and FUNNEL.index(status) > FUNNEL.index(enquiry.status):
        enquiry.status = status
        enquiry.save(update_fields=["status", "updated_at"])


def link_enquiry(
    *, name: str, phone: str, email: str, branch, status: str, by_user=None, **extra
) -> Enquiry:
    """The person's open enquiry at this branch, moved on to status, or a new one."""
    person = Q(phone=phone) if phone else Q()
    if email:
        person |= Q(email__iexact=email)
    enquiry = (
        Enquiry.objects.filter(person, branch=branch, status__in=FUNNEL).first()
        if person
        else None
    )
    if enquiry:
        if email and not enquiry.email:
            enquiry.email = email
            enquiry.save(update_fields=["email", "updated_at"])
        advance(enquiry, status)
        return enquiry
    return register_enquiry(
        Enquiry(
            name=name, phone=phone, email=email, branch=branch, status=status, **extra
        ),
        by_user=by_user,
    )


def request_trial_pass(
    *, name: str, phone: str, email: str, branch, valid_on, by_user=None, **extra
) -> TrialPass:
    """Create the one free trial a person gets, and mail the code.

    Someone who missed the day may pick a new one. Raises ValidationError when the
    trial was used or is still to come.
    """
    with transaction.atomic():
        existing = (
            TrialPass.objects.select_related("enquiry")
            .filter(Q(enquiry__phone=phone) | Q(enquiry__email__iexact=email))
            .first()
        )
        if existing and (existing.used or existing.valid_on >= timezone.localdate()):
            raise ValidationError(
                "This phone number or email already has a trial pass. "
                "Ask the branch if you need another date."
            )
        if existing:
            trial = existing
            trial.branch, trial.valid_on = branch, valid_on
            trial.save(update_fields=["branch", "valid_on", "updated_at"])
            if trial.enquiry.status == Enquiry.Status.LOST:
                trial.enquiry.status = Enquiry.Status.TRIAL
                trial.enquiry.save(update_fields=["status", "updated_at"])
        else:
            enquiry = link_enquiry(
                name=name,
                phone=phone,
                email=email,
                branch=branch,
                status=Enquiry.Status.TRIAL,
                by_user=by_user,
                **extra,
            )
            trial = TrialPass.objects.create(
                enquiry=enquiry, branch=branch, valid_on=valid_on
            )
    send_templated_email(
        f"Your free trial on {valid_on:%d %b %Y}",
        "trial_pass",
        {"trial": trial, "name": name, "branch": branch},
        email,
        branch=branch,
    )
    return trial


def visible_leads(user) -> QuerySet:
    """Admins see every lead, managers their branch, front desk the ones given to them."""
    leads = Enquiry.objects.select_related("branch", "assigned_to")
    if user.role == "ADMIN":
        return leads
    if user.home_branch_id is None:
        return leads.none()
    leads = leads.filter(branch=user.home_branch_id)
    return leads.filter(assigned_to=user) if user.role == "FRONT_DESK" else leads


def with_next_follow_up(leads: QuerySet) -> QuerySet:
    """Adds next_call: the date set in the newest follow-up of each lead."""
    newest = FollowUp.objects.filter(enquiry=OuterRef("pk")).order_by("-created_at")
    return leads.annotate(next_call=Subquery(newest.values("next_follow_up_at")[:1]))


def assignable_staff(branch) -> QuerySet:
    """Who can take a lead of this branch."""
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(
        is_active=True, home_branch=branch, role__in=["FRONT_DESK", "BRANCH_MANAGER"]
    )


def conversion_rate(start, end, branch=None) -> int:
    """Percent of the enquiries made from start to end (dates) that joined."""
    leads = Enquiry.objects.filter(created_at__date__range=(start, end))
    if branch is not None:
        leads = leads.filter(branch=branch)
    counts = leads.aggregate(
        total=Count("pk"), joined=Count("pk", filter=Q(status="CONVERTED"))
    )
    return round(counts["joined"] * 100 / counts["total"]) if counts["total"] else 0


def funnel_steps(leads: QuerySet) -> list[dict]:
    """How many leads reached each step, and what percent of all leads that is."""
    from apps.tours.models import TourBooking

    toured = Exists(
        TourBooking.objects.filter(enquiry=OuterRef("pk")).exclude(status="CANCELLED")
    )
    counts = leads.order_by().aggregate(
        total=Count("pk"),
        tour=Count("pk", filter=Q(toured) | Q(status="TOUR_BOOKED")),
        trial=Count("pk", filter=Q(trial_pass__isnull=False) | Q(status="TRIAL")),
        joined=Count("pk", filter=Q(status="CONVERTED")),
    )
    total = counts["total"]
    return [
        {
            "label": label,
            "count": counts[key],
            "percent": round(counts[key] * 100 / total) if total else 0,
        }
        for label, key in (
            ("Enquiries", "total"),
            ("Booked a tour", "tour"),
            ("Took a trial", "trial"),
            ("Joined", "joined"),
        )
    ]
