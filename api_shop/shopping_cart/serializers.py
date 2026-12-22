from rest_framework import serializers

from .models import CartItem, ShoppingCart


class CartItemSerializer(serializers.ModelSerializer):
    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        quantity = attrs.get("quantity", 1)

        if quantity is None:
            quantity = self.instance.quantity if self.instance else 1

        if quantity < 0:
            raise serializers.ValidationError({"error": "Quantity cannot be negative."})

        return attrs

    class Meta:
        model = CartItem
        fields = (
            "id",
            "product_variant",
            "quantity",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "created_at",
            "updated_at",
        )


class ShoppingCartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = ShoppingCart
        fields = (
            "id",
            "user",
            "guest_token",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "user",
            "guest_token",
            "items",
            "created_at",
            "updated_at",
        )
