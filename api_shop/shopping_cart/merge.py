import uuid

from django.db import transaction
from product_variants.models import ProductVariant
from rest_framework.request import Request
from users.models import CustomUser

from .carts import read_guest_token
from .models import CartItem, ShoppingCart


def _line_can_merge(variant: ProductVariant) -> bool:
    product = variant.product
    return bool(variant.is_active and product.is_active and variant.stock > 0)


@transaction.atomic
def merge_guest_cart(user: CustomUser, token: uuid.UUID) -> None:
    guest_cart = (
        ShoppingCart.objects.select_for_update()
        .filter(guest_token=token, user__isnull=True)
        .first()
    )
    if guest_cart is None:
        return

    user_cart = ShoppingCart.objects.select_for_update().filter(user=user).first()
    if user_cart is None:
        user_cart = ShoppingCart.objects.create(user=user)
        user_cart = ShoppingCart.objects.select_for_update().get(pk=user_cart.pk)

    guest_items = guest_cart.items.select_related(
        "product_variant",
        "product_variant__product",
    )
    for item in guest_items:
        variant = item.product_variant
        variant.refresh_from_db(fields=["stock", "is_active"])
        if not _line_can_merge(variant):
            continue

        existing = CartItem.objects.filter(
            cart=user_cart,
            product_variant=variant,
        ).first()
        current = existing.quantity if existing else 0
        quantity = min(current + item.quantity, variant.stock)
        if quantity <= 0:
            continue

        if existing:
            existing.quantity = quantity
            existing.save(update_fields=["quantity", "updated_at"])
        else:
            CartItem.objects.create(
                cart=user_cart,
                product_variant=variant,
                quantity=quantity,
            )

    guest_cart.delete()


def merge_guest_cart_from_request(request: Request, user: CustomUser) -> None:
    token = read_guest_token(request)
    if token is None:
        return
    merge_guest_cart(user, token)
