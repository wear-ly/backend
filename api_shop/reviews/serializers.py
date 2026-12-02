from collections.abc import Mapping

from django.core.files.uploadedfile import UploadedFile
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from products.models import Product
from rest_framework import serializers

from .exceptions import DuplicateReview, ReviewMediaLimit, ReviewNotAllowed
from .models import MediaType, Review, ReviewMedia
from .services import create_review, has_delivered_purchase
from .utils import (
    ALLOWED_FILES_MESSAGE,
    FILE_TOO_LARGE_MESSAGE,
    IMAGE_EXTENSIONS,
    IMAGE_MAX_BYTES,
    MAX_PHOTOS,
    MAX_VIDEOS,
    VIDEO_EXTENSIONS,
    VIDEO_MAX_BYTES,
    file_extension,
)


class ReviewMediaSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = ReviewMedia
        fields = ("url", "media_type", "sort_order")

    @extend_schema_field(serializers.CharField())
    def get_url(self, media: ReviewMedia) -> str:
        if not media.file:
            return ""
        return media.file.url


class ReviewSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    media = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ("id", "author", "rating", "comment", "created_at", "media")

    @extend_schema_field(serializers.CharField())
    def get_author(self, review: Review) -> str:
        profile = getattr(review.user, "profile", None)
        if profile is None:
            return "Customer"
        name = " ".join(
            part.strip()
            for part in (profile.first_name or "", profile.last_name or "")
            if part and part.strip()
        )
        return name or "Customer"

    @extend_schema_field(ReviewMediaSerializer(many=True))
    def get_media(self, review):
        items = list(review.media.all())
        photos = [item for item in items if item.media_type == MediaType.IMAGE]
        videos = [item for item in items if item.media_type == MediaType.VIDEO]
        photos.sort(key=lambda item: (item.sort_order, item.id))
        videos.sort(key=lambda item: item.id)
        return ReviewMediaSerializer(
            photos + videos,
            many=True,
            context=self.context,
        ).data


class ReviewListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = ReviewSerializer(many=True)
    average_rating = serializers.FloatField(allow_null=True)
    reviews_count = serializers.IntegerField()
    rating_distribution = serializers.DictField(child=serializers.IntegerField())


@extend_schema_field(OpenApiTypes.BINARY)
class ReviewBinaryFileField(serializers.FileField):
    """File upload. The schema uses format binary so Swagger shows a file picker."""


class ReviewCreateSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(
        max_length=2000,
        allow_blank=False,
        trim_whitespace=True,
    )
    photos = serializers.ListField(
        child=ReviewBinaryFileField(),
        required=False,
        write_only=True,
        max_length=MAX_PHOTOS,
        help_text="Optional. Up to 5 photos: jpg, jpeg, png or webp, 8 MB each.",
    )
    video = ReviewBinaryFileField(
        required=False,
        allow_null=True,
        write_only=True,
        help_text="Optional. One video: mp4 or webm, 30 MB.",
    )

    def to_internal_value(self, data: Mapping[str, object]) -> dict[str, object]:
        payload = {
            "product": data.get("product"),
            "rating": data.get("rating"),
            "comment": data.get("comment"),
        }
        return super().to_internal_value(payload)

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        request = self.context["request"]
        user = request.user
        product = attrs["product"]

        if not has_delivered_purchase(user, product):
            raise ReviewNotAllowed()

        if Review.objects.filter(user=user, product=product).exists():
            raise serializers.ValidationError(
                {"detail": "You have already reviewed this product."}
            )

        photos = request.FILES.getlist("photos")
        videos = request.FILES.getlist("video")
        if len(photos) > MAX_PHOTOS or len(videos) > MAX_VIDEOS:
            raise ReviewMediaLimit()

        for photo in photos:
            _validate_upload(photo, kind="image")
        for video in videos:
            _validate_upload(video, kind="video")

        attrs["photos"] = photos
        attrs["videos"] = videos
        return attrs

    def create(self, validated_data):
        try:
            return create_review(
                user=self.context["request"].user,
                product=validated_data["product"],
                rating=validated_data["rating"],
                comment=validated_data["comment"],
                photos=validated_data["photos"],
                videos=validated_data["videos"],
            )
        except DuplicateReview as exc:
            raise serializers.ValidationError(
                {"detail": "You have already reviewed this product."}
            ) from exc


def _validate_upload(uploaded: UploadedFile, *, kind: str) -> None:
    extension = file_extension(uploaded.name)
    allowed = IMAGE_EXTENSIONS if kind == "image" else VIDEO_EXTENSIONS
    field = "photos" if kind == "image" else "video"
    if extension not in allowed:
        raise serializers.ValidationError({field: ALLOWED_FILES_MESSAGE})
    limit = IMAGE_MAX_BYTES if kind == "image" else VIDEO_MAX_BYTES
    if uploaded.size > limit:
        raise serializers.ValidationError({field: FILE_TOO_LARGE_MESSAGE})
