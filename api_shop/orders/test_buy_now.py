import uuid
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from product_variants.models import ProductVariant
from rest_framework.response import Response
from rest_framework.test import APIClient
from shopping_cart.models import CartItem, ShoppingCart
from users.models import CustomUser

from orders.models import CheckoutSession, Order

pytestmark = pytest.mark.django_db

CHECKOUT: dict[str, str] = {
    "first_name": "Ivan",
    "last_name": "Petrenko",
    "phone": "+380501234567",
    "shipping_address": "Kyiv, Khreshchatyk St, 1",
}

MakeVariant = Callable[..., ProductVariant]
SESSIONS_URL = reverse("checkout-sessions-list")
ORDERS_URL = reverse("orders-list")


@pytest.fixture
def guest_client() -> APIClient:
    return APIClient()


def session_detail_url(session_id: uuid.UUID | str) -> str:
    return reverse("checkout-sessions-detail", args=[session_id])


def create_session(
    client: APIClient,
    variant: ProductVariant,
    quantity: int = 1,
    **extra: object,
) -> Response:
    return client.post(
        SESSIONS_URL,
        {"product_variant": variant.id, "quantity": quantity, **extra},
        format="json",
    )


def place_session_order(
    client: APIClient,
    session_id: uuid.UUID | str,
    **overrides: object,
) -> Response:
    return client.post(
        ORDERS_URL,
        {**CHECKOUT, "checkout_session": str(session_id), **overrides},
        format="json",
    )


def add_to_cart(
    user: CustomUser, variant: ProductVariant, quantity: int = 1
) -> CartItem:
    cart, _ = ShoppingCart.objects.get_or_create(user=user)
    return CartItem.objects.create(
        cart=cart,
        product_variant=variant,
        quantity=quantity,
    )


def test_guest_can_create_a_checkout_session(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(price="1500.00", stock=5)

    response = create_session(guest_client, variant, 2)

    assert response.status_code == 201
    body = response.json()
    uuid.UUID(body["id"])
    assert body["product_variant"] == variant.id
    assert body["quantity"] == 2
    assert body["sku"] == variant.sku
    assert Decimal(body["unit_price"]) == Decimal("1500.00")
    assert Decimal(body["line_total"]) == Decimal("3000.00")
    assert CheckoutSession.objects.filter(pk=body["id"]).exists()
    variant.refresh_from_db()
    assert variant.stock == 5


def test_authenticated_user_can_create_a_checkout_session(
    api_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=4)

    response = create_session(api_client, variant)

    assert response.status_code == 201
    assert response.json()["quantity"] == 1
    variant.refresh_from_db()
    assert variant.stock == 4


def test_session_quantity_defaults_to_one(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=3)

    response = guest_client.post(
        SESSIONS_URL,
        {"product_variant": variant.id},
        format="json",
    )

    assert response.status_code == 201
    assert response.json()["quantity"] == 1


def test_session_above_stock_is_rejected(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=2)

    response = create_session(guest_client, variant, 3)

    assert response.status_code == 400
    assert response.json() == {
        "detail": f"Not enough stock for {variant.sku}: requested 3, available 2."
    }
    assert CheckoutSession.objects.count() == 0
    variant.refresh_from_db()
    assert variant.stock == 2


@pytest.mark.parametrize(
    "options",
    [
        {"is_active": False},
        {"product_is_active": False},
        {"product_is_hidden": True},
    ],
)
def test_unavailable_variant_cannot_start_checkout(
    guest_client: APIClient,
    make_variant: MakeVariant,
    options: dict[str, bool],
) -> None:
    variant = make_variant(**options)

    response = create_session(guest_client, variant)

    assert response.status_code == 400
    assert response.json() == {"detail": f"{variant.sku} is not available."}
    assert CheckoutSession.objects.count() == 0


def test_session_without_price_in_currency_is_rejected(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(price="10.00", currency="UAH")

    response = create_session(guest_client, variant, currency_code="USD")

    assert response.status_code == 400
    assert response.json() == {"detail": f"{variant.sku} has no price in USD."}
    assert CheckoutSession.objects.count() == 0


def test_get_returns_the_session_line(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(price="99.99", stock=5, color_name="White")
    session_id = create_session(guest_client, variant, 2).json()["id"]

    response = guest_client.get(session_detail_url(session_id))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == session_id
    assert body["product_variant"] == variant.id
    assert body["product_name"] == variant.product.name
    assert body["sku"] == variant.sku
    assert body["size"] == "M"
    assert body["color"] == "White"
    assert body["quantity"] == 2
    assert body["currency_code"] == "UAH"
    assert Decimal(body["unit_price"]) == Decimal("99.99")
    assert Decimal(body["line_total"]) == Decimal("199.98")


def test_expired_session_get_returns_404(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant()
    session_id = create_session(guest_client, variant).json()["id"]
    CheckoutSession.objects.filter(pk=session_id).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )

    response = guest_client.get(session_detail_url(session_id))

    assert response.status_code == 404


def test_unknown_session_get_returns_404(guest_client: APIClient) -> None:
    response = guest_client.get(session_detail_url(uuid.uuid4()))

    assert response.status_code == 404


def test_order_from_session_leaves_the_cart_untouched(
    api_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    cart_variant = make_variant(price="50.00", stock=8, color_name="White")
    buy_now_variant = make_variant(price="1500.00", stock=5)
    add_to_cart(user, cart_variant, 3)
    session_id = create_session(api_client, buy_now_variant, 2).json()["id"]

    response = place_session_order(api_client, session_id)

    assert response.status_code == 201
    body = response.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["product_variant"] == buy_now_variant.id
    assert body["items"][0]["quantity"] == 2
    assert Decimal(body["total_amount"]) == Decimal("3000.00")
    assert Order.objects.count() == 1
    assert not CheckoutSession.objects.filter(pk=session_id).exists()

    buy_now_variant.refresh_from_db()
    cart_variant.refresh_from_db()
    assert buy_now_variant.stock == 3
    assert cart_variant.stock == 8

    cart_item = CartItem.objects.get(cart__user=user)
    assert cart_item.product_variant_id == cart_variant.id
    assert cart_item.quantity == 3


def test_repeat_order_from_the_same_session_is_rejected(
    api_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)
    session_id = create_session(api_client, variant, 2).json()["id"]

    first = place_session_order(api_client, session_id)
    second = place_session_order(api_client, session_id)

    assert first.status_code == 201
    assert second.status_code == 400
    assert Order.objects.count() == 1
    variant.refresh_from_db()
    assert variant.stock == 3


def test_expired_session_cannot_be_ordered(
    api_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)
    session_id = create_session(api_client, variant, 1).json()["id"]
    CheckoutSession.objects.filter(pk=session_id).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )

    response = place_session_order(api_client, session_id)

    assert response.status_code == 400
    assert Order.objects.count() == 0
    assert CheckoutSession.objects.filter(pk=session_id).exists()
    variant.refresh_from_db()
    assert variant.stock == 5


def test_stock_gone_before_session_checkout_changes_nothing(
    api_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=4)
    cart_variant = make_variant(stock=6, color_name="White")
    add_to_cart(user, cart_variant, 2)
    session_id = create_session(api_client, variant, 3).json()["id"]
    ProductVariant.objects.filter(pk=variant.pk).update(stock=1)

    response = place_session_order(api_client, session_id)

    assert response.status_code == 400
    assert response.json() == {
        "detail": f"Not enough stock for {variant.sku}: requested 3, available 1."
    }
    assert Order.objects.count() == 0
    assert CheckoutSession.objects.filter(pk=session_id).exists()
    variant.refresh_from_db()
    cart_variant.refresh_from_db()
    assert variant.stock == 1
    assert cart_variant.stock == 6
    assert CartItem.objects.get(cart__user=user).quantity == 2


def test_session_order_requires_authentication(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant()
    session_id = create_session(guest_client, variant).json()["id"]

    response = place_session_order(guest_client, session_id)

    assert response.status_code == 401
    assert Order.objects.count() == 0
    assert CheckoutSession.objects.filter(pk=session_id).exists()


def test_cart_checkout_still_works_without_a_session(
    api_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)
    add_to_cart(user, variant, 2)

    response = api_client.post(ORDERS_URL, CHECKOUT, format="json")

    assert response.status_code == 201
    assert Order.objects.count() == 1
    assert not CartItem.objects.filter(cart__user=user).exists()
    variant.refresh_from_db()
    assert variant.stock == 3


def test_buy_now_endpoints_are_documented_in_swagger_schema() -> None:
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]

    assert set(paths["/api/orders/checkout-sessions/"]) == {"post"}
    assert set(paths["/api/orders/checkout-sessions/{id}/"]) == {"get"}
    assert "checkout_session" in str(
        paths["/api/orders/"]["post"]["requestBody"]["content"]["application/json"][
            "schema"
        ]
    ) or "checkout_session" in str(
        SchemaGenerator().get_schema(request=None, public=True)["components"][
            "schemas"
        ]["OrderCreate"]
    )
