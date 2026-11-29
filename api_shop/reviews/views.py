from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, serializers, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.serializers import ValidationError
from rest_framework.viewsets import GenericViewSet

from .models import Review
from .serializers import ReviewCreateSerializer, ReviewSerializer
from .services import review_stats

REVIEW_EXAMPLE = {
    "id": 1,
    "author": "Maria S.",
    "rating": 5,
    "comment": "Very nice hoodie",
    "created_at": "2026-11-29T12:00:00Z",
    "media": [
        {
            "url": "https://example.com/reviews/1/image/front.png",
            "media_type": "image",
            "sort_order": 0,
        },
        {
            "url": "https://example.com/reviews/1/video/clip.mp4",
            "media_type": "video",
            "sort_order": 0,
        },
    ],
}


class ReviewListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = ReviewSerializer(many=True)
    average_rating = serializers.FloatField(allow_null=True)
    reviews_count = serializers.IntegerField()
    rating_distribution = serializers.DictField(child=serializers.IntegerField())


@extend_schema_view(
    list=extend_schema(
        summary="List reviews for a product",
        description=(
            "Public page of reviews, newest first. Includes the average rating, "
            "the total count and the number of reviews for each star from 1 to 5."
        ),
        parameters=[
            OpenApiParameter(
                name="product",
                type=int,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Product id.",
            ),
        ],
        responses={
            200: ReviewListResponseSerializer,
            400: OpenApiResponse(
                description="Query parameter product is missing or invalid."
            ),
        },
    ),
    create=extend_schema(
        summary="Create a review",
        description=(
            "Authenticated buyers with a delivered order that contains this "
            "product can leave one review. Photos (up to 5: jpg, jpeg, png, "
            "webp, 8 MB) and one video (mp4 or webm, 30 MB) are optional. "
            "Send JSON when there are no files, or multipart/form-data with "
            "photos and video."
        ),
        request={"multipart/form-data": ReviewCreateSerializer},
        responses={
            201: ReviewSerializer,
            400: OpenApiResponse(
                description=(
                    "Invalid fields, a duplicate review, more than 5 photos or "
                    "1 video, or a file of the wrong type or size."
                ),
            ),
            401: OpenApiResponse(description="Not authenticated."),
            403: OpenApiResponse(
                description=(
                    "No delivered purchase of this product. "
                    '{"code": "review_not_allowed", "detail": "..."}'
                ),
            ),
        },
        examples=[
            OpenApiExample(
                "Created review",
                value=REVIEW_EXAMPLE,
                response_only=True,
                status_codes=["201"],
            ),
        ],
    ),
)
class ReviewViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, GenericViewSet):
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = PageNumberPagination

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get_serializer_class(self):
        if self.action == "create":
            return ReviewCreateSerializer
        return ReviewSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Review.objects.none()
        return Review.objects.select_related("user__profile").prefetch_related("media")

    def list(self, request, *args, **kwargs):
        product = request.query_params.get("product")
        if product is None or product == "":
            raise ValidationError({"product": "This field is required."})
        try:
            product_id = int(product)
        except (TypeError, ValueError):
            raise ValidationError({"product": "A valid integer is required."}) from None

        queryset = self.get_queryset().filter(product_id=product_id)
        stats = review_stats(queryset)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page, many=True)
        response = self.get_paginated_response(serializer.data)
        response.data.update(stats)
        return response

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = serializer.save()
        review = self.get_queryset().get(pk=review.pk)
        return Response(
            ReviewSerializer(review, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )
