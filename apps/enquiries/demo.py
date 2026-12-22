"""Sample leads, follow-ups and trial passes."""

from datetime import timedelta

from django.utils import timezone

from .models import Enquiry, FollowUp, TrialPass

# name, branch number, interest, source, status, days ago, message
LEADS = [
    ("Ananya Rao", 0, "MEMBERSHIP", "WEBSITE", "NEW", 0, "Is there parking?"),
    ("Karan Malhotra", 0, "PERSONAL_TRAINING", "INSTAGRAM", "NEW", 1, ""),
    ("Meera Iyer", 0, "CLASSES", "WEBSITE", "CONTACTED", 2, "Early morning yoga?"),
    ("Farhan Sheikh", 0, "MEMBERSHIP", "WALK_IN", "CONTACTED", 4, ""),
    ("Divya Menon", 0, "MEMBERSHIP", "REFERRAL", "TOUR_BOOKED", 3, ""),
    ("Rahul Bose", 0, "MEMBERSHIP", "WEBSITE", "TOUR_BOOKED", 5, ""),
    ("Ishita Verma", 0, "CLASSES", "INSTAGRAM", "TRIAL", 6, "I have a knee problem."),
    ("Nikhil Joshi", 0, "MEMBERSHIP", "WALK_IN", "CONVERTED", 20, ""),
    ("Tara Pillai", 0, "MEMBERSHIP", "WEBSITE", "LOST", 25, "Looking for a pool."),
    ("Joseph Dsouza", 1, "CORPORATE", "WEBSITE", "NEW", 1, "We are a team of 12."),
    ("Sana Qureshi", 1, "CLASSES", "INSTAGRAM", "CONTACTED", 3, ""),
    ("Harpreet Gill", 2, "MEMBERSHIP", "WEBSITE", "NEW", 2, ""),
    ("Lakshmi Reddy", 3, "PERSONAL_TRAINING", "REFERRAL", "TRIAL", 4, ""),
    ("Aman Gupta", 4, "MEMBERSHIP", "WEBSITE", "CONTACTED", 6, ""),
]
FIRST_PHONE = 9000000101


def load(ctx):
    now, today = timezone.now(), timezone.localdate()
    front_desk = ctx.staff["front_desk"]
    for number, lead in enumerate(LEADS):
        name, branch, interest, source, status, days_ago, message = lead
        enquiry, created = Enquiry.objects.get_or_create(
            email=f"{name.lower().replace(' ', '.')}@example.com",
            defaults={
                "name": name,
                "phone": str(FIRST_PHONE + number),
                "branch": ctx.branches[branch],
                "interest": interest,
                "source": source,
                "utm_source": "instagram" if source == "INSTAGRAM" else "",
                "status": status,
                "message": message,
                "assigned_to": (
                    front_desk
                    if front_desk.home_branch_id == ctx.branches[branch].pk
                    else None
                ),
            },
        )
        if not created:
            continue
        Enquiry.objects.filter(pk=enquiry.pk).update(
            created_at=now - timedelta(days=days_ago, hours=1 + number % 5)
        )
        if status != "NEW":
            FollowUp.objects.create(
                enquiry=enquiry,
                staff=enquiry.assigned_to,
                channel="WHATSAPP" if number % 2 else "CALL",
                notes=(
                    "Wants a pool, which we do not have."
                    if status == "LOST"
                    else "Explained the plans and the timetable."
                ),
                next_follow_up_at=(
                    None
                    if status in ("LOST", "CONVERTED")
                    else now + timedelta(days=number % 3, hours=3)
                ),
            )
        if status == "TRIAL":
            TrialPass.objects.create(
                enquiry=enquiry,
                branch=enquiry.branch,
                valid_on=today + timedelta(days=number % 4),
            )
