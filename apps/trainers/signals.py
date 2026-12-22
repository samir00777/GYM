from django.conf import settings
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.core.utils import generate_unique_slug

from .models import TrainerProfile, TrainerReview


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_trainer_profile(sender, instance, raw=False, **kwargs):
    """Every user with the Trainer role gets a trainer profile."""
    if raw or instance.role != "TRAINER":
        return
    if not TrainerProfile.objects.filter(user=instance).exists():
        TrainerProfile.objects.create(
            user=instance,
            slug=generate_unique_slug(
                TrainerProfile, instance.get_full_name() or "trainer"
            ),
            branch=instance.home_branch,
            gender=instance.gender,
        )


@receiver([post_save, post_delete], sender=TrainerReview)
def update_trainer_rating(sender, instance, raw=False, **kwargs):
    """Keep the average rating right after every review change."""
    if not raw:
        trainer = TrainerProfile.objects.filter(pk=instance.trainer_id).first()
        if trainer:
            trainer.update_rating()
