from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import ReviewMedia


@receiver(post_delete, sender=ReviewMedia)
def delete_review_media_file(
    sender: type[ReviewMedia],
    instance: ReviewMedia,
    **kwargs: object,
) -> None:
    if instance.file:
        instance.file.delete(save=False)
