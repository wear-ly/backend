from addons.mixins import TimeStampMixin
from django.conf import settings
from django.db import models
from product_variants.models import ProductVariant


class ShoppingCart(TimeStampMixin):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="shopping_cart",
        null=True,
        blank=True,
    )
    guest_token = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
    )

    def __str__(self) -> str:
        if self.user_id:
            return f"Shopping cart of {self.user.email}"
        return f"Guest cart {self.guest_token}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, guest_token__isnull=True)
                    | models.Q(user__isnull=True, guest_token__isnull=False)
                ),
                name="shopping_cart_user_xor_guest_token",
            )
        ]


class CartItem(TimeStampMixin):
    cart = models.ForeignKey(
        ShoppingCart,
        on_delete=models.CASCADE,
        related_name="items",
    )

    product_variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        related_name="cart_items",
    )

    quantity = models.PositiveIntegerField(
        default=1,
    )

    def __str__(self) -> str:
        return f"{self.product_variant.sku} x {self.quantity}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product_variant"],
                name="unique_cart_product_variant",
            )
        ]
