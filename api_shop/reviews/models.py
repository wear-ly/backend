from addons.mixins import TimeStampMixin
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from products.models import Product

from .storage import ReviewMediaStorage
from .utils import review_media_upload_path


class MediaType(models.TextChoices):
    IMAGE = "image", "Image"
    VIDEO = "video", "Video"


class Review(TimeStampMixin):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(max_length=2000)

    def __str__(self):
        return f"Review #{self.pk} on {self.product_id}"

    class Meta:
        verbose_name = "Review"
        verbose_name_plural = "Reviews"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_review_per_user_product",
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="review_rating_between_1_and_5",
            ),
        ]
        indexes = [
            models.Index(fields=["product"]),
        ]


class ReviewMedia(TimeStampMixin):
    review = models.ForeignKey(
        Review,
        on_delete=models.CASCADE,
        related_name="media",
    )
    file = models.FileField(
        upload_to=review_media_upload_path,
        storage=ReviewMediaStorage(),
    )
    media_type = models.CharField(
        max_length=10,
        choices=MediaType.choices,
    )
    sort_order = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.review_id} {self.media_type}"

    class Meta:
        verbose_name = "Review media"
        verbose_name_plural = "Review media"
        ordering = ["media_type", "sort_order", "id"]
        indexes = [
            models.Index(fields=["review"]),
        ]
