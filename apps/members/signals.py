from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import MemberProfile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_member_profile(sender, instance, raw=False, **kwargs):
    """Every user with the Member role gets a member profile."""
    if not raw and instance.role == "MEMBER":
        MemberProfile.objects.get_or_create(
            user=instance, defaults={"branch": instance.home_branch}
        )
