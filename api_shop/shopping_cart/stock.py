from product_variants.models import ProductVariant
from rest_framework import serializers


def ensure_quantity_fits_stock(variant: ProductVariant, quantity: int) -> None:
    if quantity > variant.stock:
        raise serializers.ValidationError(
            {
                "detail": (
                    f"Not enough stock for {variant.sku}: "
                    f"requested {quantity}, available {variant.stock}."
                )
            }
        )
