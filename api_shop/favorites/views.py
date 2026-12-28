from django.db import IntegrityError, transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated

from .models import Favorite
from .serializers import FavoriteSerializer, FavoriteUserSerializer
from django.db.models import Prefetch
from product_images.models import MediaType, ProductImage
from currencies.services import price_subquery
from product_variants.models import ProductVariant


class FavoriteViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = FavoriteSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Favorite.objects.filter(user=self.request.user).order_by(
            "-created_at", "-id"
        )

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                serializer.save(user=self.request.user)
        except IntegrityError:
            raise serializers.ValidationError(
                {"product_variant": "This product variant is already in favorites."}
            )


class FavoriteUserListAPIView(ListAPIView):
    serializer_class = FavoriteUserSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        variants_qs = (
            ProductVariant.objects.select_related(
                "product",
                "product__brand",
                "size",
                "color",
            )
            .annotate(
                price_uah=price_subquery("UAH", "pk"),
                price_usd=price_subquery("USD", "pk"),
            )
            .prefetch_related(
                Prefetch(
                    "images",
                    queryset=ProductImage.objects.filter(
                        media_type=MediaType.IMAGE
                    ).order_by("-is_main", "sort_order", "id"),
                )
            )
        )

        return (
            Favorite.objects.filter(user=self.request.user)
            .prefetch_related(
                Prefetch("product_variant", queryset=variants_qs)
            )
            .order_by("-created_at", "-id")
        )