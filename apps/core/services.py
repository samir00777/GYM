"""Messages from the contact page: who hears about them and who may read them."""

from django.contrib.auth import get_user_model
from django.db.models import QuerySet
from django.urls import reverse

from .models import ContactMessage
from .utils import send_templated_email


def notify_contact_message(message: ContactMessage) -> int:
    """Tell the staff who answer this message. Returns how many people were told.

    A message for a branch goes to its front desk and manager. The admins get the others,
    and every complaint and franchise question.
    """
    from apps.notifications.services import notify

    staff = get_user_model().objects.filter(is_active=True)
    people = list(
        staff.filter(
            role__in=["FRONT_DESK", "BRANCH_MANAGER"], home_branch=message.branch_id
        )
        if message.branch_id
        else []
    )
    if not people or message.topic in ("COMPLAINT", "FRANCHISE"):
        people += staff.filter(role="ADMIN")
    for person in people:
        notify(
            person,
            f"New message: {message.get_topic_display()}",
            f"{message.name} wrote to us. Answer within one working day.",
            f"{reverse('core:contact_inbox')}#{message.reference}",
        )
    return len(people)


def thank_visitor(message: ContactMessage) -> None:
    """Confirm to the visitor that the message arrived.

    Anybody can type any address, so the email repeats nothing that was typed.
    """
    send_templated_email(
        "Thank you for your message",
        "thank_you",
        {
            "what": "message",
            "branch": message.branch,
            "reference": message.reference,
            "next_step": "We answer within one working day, Monday to Saturday from "
            "9 am to 6 pm.",
        },
        message.email,
        branch=message.branch,
    )


def visible_contact_messages(user) -> QuerySet:
    """Admins see all messages, other staff those of their branch."""
    messages = ContactMessage.objects.select_related("branch", "assigned_to")
    if user.role == "ADMIN":
        return messages
    if not user.home_branch_id:
        return messages.none()
    return messages.filter(branch=user.home_branch_id)
