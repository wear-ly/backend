from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count
from orders.models import OrderItem, OrderStatus

from .exceptions import DuplicateReview
from .models import MediaType, Review, ReviewMedia


def has_delivered_purchase(user, product):
    return OrderItem.objects.filter(
        order__user=user,
        order__status=OrderStatus.DELIVERED,
        product_variant__product=product,
    ).exists()


def review_stats(queryset):
    total = queryset.count()
    if total == 0:
        average = None
    else:
        raw = queryset.aggregate(avg=Avg("rating"))["avg"]
        if isinstance(raw, float):
            raw = Decimal(str(raw))
        average = float(Decimal(raw).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

    distribution = {str(star): 0 for star in range(1, 6)}
    for row in queryset.values("rating").annotate(total=Count("id")):
        distribution[str(row["rating"])] = row["total"]

    return {
        "average_rating": average,
        "reviews_count": total,
        "rating_distribution": distribution,
    }


def create_review(*, user, product, rating, comment, photos, videos):
    try:
        with transaction.atomic():
            review = Review.objects.create(
                user=user,
                product=product,
                rating=rating,
                comment=comment,
            )
            _store_media(review, photos, videos)
            return review
    except IntegrityError as exc:
        raise DuplicateReview from exc


def _store_media(review, photos, videos):
    stored = []
    try:
        for index, photo in enumerate(photos):
            media = ReviewMedia(
                review=review,
                media_type=MediaType.IMAGE,
                sort_order=index,
                file=photo,
            )
            media.save()
            stored.append(media)
        for video in videos:
            media = ReviewMedia(
                review=review,
                media_type=MediaType.VIDEO,
                sort_order=0,
                file=video,
            )
            media.save()
            stored.append(media)
    except Exception:
        for media in stored:
            if media.file:
                media.file.delete(save=False)
        raise
