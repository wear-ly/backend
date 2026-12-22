from collections.abc import Sequence
from decimal import Decimal

from currencies.services import price_subquery, resolve_currency_code
from django.db import transaction
from django.utils import timezone
from product_variants.models import ProductVariant
from rest_framework import serializers
from shopping_cart.models import ShoppingCart
from shopping_cart.stock import ensure_quantity_fits_stock
from users.models import CustomUser

from .models import CheckoutSession, Order, OrderItem

SESSION_UNAVAILABLE = "Checkout session is no longer available."


def _currency_from_data(data: dict[str, object]) -> str:
    raw = data.get("currency_code")
    return resolve_currency_code(raw if isinstance(raw, str) else None)


def _ensure_variant_is_sellable(
    variant: ProductVariant | None,
    currency_code: str,
) -> ProductVariant:
    if variant is None:
        raise serializers.ValidationError(
            {"detail": "Some items in the cart are no longer available."}
        )

    product = variant.product

    if not (variant.is_active and product.is_active and not product.is_hidden):
        raise serializers.ValidationError(
            {"detail": f"{variant.sku} is not available."}
        )

    if variant.unit_price is None or variant.unit_price <= 0:
        raise serializers.ValidationError(
            {"detail": f"{variant.sku} has no price in {currency_code}."}
        )

    return variant


def _ensure_can_be_bought(
    variant: ProductVariant | None, quantity: int, currency_code: str
) -> ProductVariant:
    sellable = _ensure_variant_is_sellable(variant, currency_code)
    ensure_quantity_fits_stock(sellable, quantity)
    return sellable


def _priced_variant(
    variant_id: int,
    currency_code: str,
    *,
    lock: bool,
) -> ProductVariant | None:
    queryset = ProductVariant.objects.select_related(
        "product", "size", "color"
    ).annotate(unit_price=price_subquery(currency_code, "pk"))
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    return queryset.filter(pk=variant_id).first()


def _lock_variants(
    variant_ids: Sequence[int],
    currency_code: str,
) -> dict[int, ProductVariant]:
    return {
        variant.pk: variant
        for variant in ProductVariant.objects.select_for_update(of=("self",))
        .select_related("product", "size", "color")
        .annotate(unit_price=price_subquery(currency_code, "pk"))
        .filter(pk__in=variant_ids)
        .order_by("pk")
    }


def _build_order(
    user: CustomUser,
    data: dict[str, object],
    lines: Sequence[tuple[int, int]],
    currency_code: str,
) -> Order:
    variants = _lock_variants([variant_id for variant_id, _ in lines], currency_code)

    order_items: list[OrderItem] = []
    total_amount = Decimal("0.00")

    for variant_id, quantity in lines:
        variant = _ensure_can_be_bought(
            variants.get(variant_id),
            quantity,
            currency_code,
        )

        line_total = variant.unit_price * quantity
        total_amount += line_total

        order_items.append(
            OrderItem(
                product_variant=variant,
                product_name=variant.product.name,
                sku=variant.sku,
                size=variant.size.name,
                color=variant.color.name,
                unit_price=variant.unit_price,
                quantity=quantity,
                line_total=line_total,
            )
        )

        variant.stock -= quantity

    order = Order.objects.create(
        user=user,
        email=user.email,
        currency_code=currency_code,
        total_amount=total_amount,
        first_name=data["first_name"],
        last_name=data["last_name"],
        phone=data["phone"],
        shipping_address=data["shipping_address"],
        comment=data.get("comment", ""),
    )

    for order_item in order_items:
        order_item.order = order

    OrderItem.objects.bulk_create(order_items)

    for variant in variants.values():
        variant.save(update_fields=["stock", "updated_at"])

    return order


def session_payload(
    session: CheckoutSession,
    currency_code: str,
) -> dict[str, object]:
    variant = _ensure_variant_is_sellable(
        _priced_variant(session.product_variant_id, currency_code, lock=False),
        currency_code,
    )

    return {
        "id": session.id,
        "expires_at": session.expires_at,
        "currency_code": currency_code,
        "product_variant": variant.pk,
        "product_name": variant.product.name,
        "sku": variant.sku,
        "size": variant.size.name,
        "color": variant.color.name,
        "quantity": session.quantity,
        "unit_price": variant.unit_price,
        "line_total": variant.unit_price * session.quantity,
    }


def create_checkout_session(
    variant: ProductVariant,
    quantity: int,
    currency_code: str,
) -> CheckoutSession:
    priced = _priced_variant(variant.pk, currency_code, lock=False)
    _ensure_can_be_bought(priced, quantity, currency_code)
    return CheckoutSession.objects.create(
        product_variant=variant,
        quantity=quantity,
    )


@transaction.atomic
def create_order_from_cart(user: CustomUser, data: dict[str, object]) -> Order:
    """Turn the whole cart of ``user`` into an order.

    Everything runs in one transaction. The cart row and the variant rows are
    locked, so two checkouts can neither sell the same last unit twice nor
    build two orders from one cart. Any problem aborts the transaction and the
    cart and the stock stay untouched.
    """
    currency_code = _currency_from_data(data)

    # Lock the cart first: a double-clicked "Place order" waits here and then
    # finds an empty cart instead of creating a duplicate order.
    cart = ShoppingCart.objects.select_for_update().filter(user=user).first()
    cart_items = list(cart.items.filter(quantity__gt=0).order_by("id")) if cart else []

    if not cart_items:
        raise serializers.ValidationError({"detail": "Cart is empty."})

    order = _build_order(
        user,
        data,
        [(item.product_variant_id, item.quantity) for item in cart_items],
        currency_code,
    )
    cart.items.all().delete()
    return order


@transaction.atomic
def create_order_from_session(user: CustomUser, data: dict[str, object]) -> Order:
    """Turn one Buy Now checkout session into an order.

    The cart is not read and not changed. The session row is locked so a
    double-clicked checkout waits and then finds the session already used.
    """
    session = (
        CheckoutSession.objects.select_for_update()
        .filter(pk=data["checkout_session"])
        .first()
    )
    if session is None or session.expires_at <= timezone.now():
        raise serializers.ValidationError({"detail": SESSION_UNAVAILABLE})

    currency_code = _currency_from_data(data)
    order = _build_order(
        user,
        data,
        [(session.product_variant_id, session.quantity)],
        currency_code,
    )
    session.delete()
    return order
