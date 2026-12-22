from profiles.validators import validate_phone
from rest_framework import serializers

from .models import Order, OrderItem


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = (
            "id",
            "product_variant",
            "product_name",
            "sku",
            "size",
            "color",
            "unit_price",
            "quantity",
            "line_total",
        )
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "status",
            "currency_code",
            "total_amount",
            "first_name",
            "last_name",
            "phone",
            "email",
            "shipping_address",
            "comment",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class OrderCreateSerializer(serializers.Serializer):
    """Checkout form. Items come from the cart, or from a Buy Now session."""

    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    phone = serializers.CharField(
        max_length=16,
        validators=[validate_phone],
        help_text="International format, e.g. +380501234567.",
    )
    shipping_address = serializers.CharField(max_length=500)
    comment = serializers.CharField(
        max_length=1000,
        required=False,
        allow_blank=True,
    )
    currency_code = serializers.CharField(
        min_length=3,
        max_length=3,
        required=False,
        help_text=(
            "Currency to price the order in, e.g. UAH. Defaults to the store "
            "currency. Every item must have a price in it."
        ),
    )
    checkout_session = serializers.UUIDField(
        required=False,
        help_text=(
            "Buy Now session id. When set, the order contains only that "
            "session's item and the cart is left unchanged."
        ),
    )


class CheckoutSessionCreateSerializer(serializers.Serializer):
    product_variant = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, required=False, default=1)
    currency_code = serializers.CharField(
        min_length=3,
        max_length=3,
        required=False,
        help_text="Currency to price the session in, e.g. UAH.",
    )


class CheckoutSessionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    currency_code = serializers.CharField(read_only=True)
    product_variant = serializers.IntegerField(read_only=True)
    product_name = serializers.CharField(read_only=True)
    sku = serializers.CharField(read_only=True)
    size = serializers.CharField(read_only=True)
    color = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    unit_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
    )
    line_total = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )
