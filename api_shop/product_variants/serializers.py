from colors.serializers import ColorSerializer
from product_images.serializers import (
    ProductImagesForFavoriteSerializer,
)
from rest_framework import serializers
from sizes.serializers import SizeSerializer

from .models import ProductVariant


class ProductVariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = (
            "id",
            "product",
            "size",
            "color",
            "sku",
            "stock",
            "price",
            "gender",
            "is_active",
        )


class ProductVariantForFavoriteSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(source="product.id", read_only=True)
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    product_title = serializers.CharField(source="product.name", read_only=True)
    product_title_eng = serializers.CharField(
        source="product.name_eng",
        read_only=True,
    )
    brand = serializers.CharField(source="product.brand.name", read_only=True)
    price_uah = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )
    price_usd = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )
    size = SizeSerializer(read_only=True)
    color = ColorSerializer(read_only=True)
    images = ProductImagesForFavoriteSerializer(many=True, read_only=True)

    class Meta:
        model = ProductVariant
        fields = (
                "id",
                "product_id",
                "product_slug",
                "product_title",
                "product_title_eng",
                "brand",
                "images",
                "size",
                "color",
                "sku",
                "stock",
                "price",
                "price_uah",
                "price_usd",
                "gender",
                "is_active",
        )
        read_only_fields = fields
