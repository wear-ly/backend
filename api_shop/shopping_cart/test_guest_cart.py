import uuid
from collections.abc import Callable

import pytest
from django.urls import reverse
from product_variants.models import ProductVariant
from pytest_django.fixtures import Settings
from rest_framework.response import Response
from rest_framework.test import APIClient
from users.models import CustomUser

from shopping_cart.models import CartItem, ShoppingCart

pytestmark = pytest.mark.django_db

CART_URL = reverse("shopping-cart-list")
LIST_URL = reverse("cart-items-list")
LOGIN_URL = reverse("token_obtain_pair")
GOOGLE_URL = reverse("google-auth")

MakeVariant = Callable[..., ProductVariant]
GoogleClaims = Callable[..., dict[str, object]]


@pytest.fixture
def guest_client() -> APIClient:
    return APIClient()


@pytest.fixture
def google_claims(monkeypatch: pytest.MonkeyPatch) -> GoogleClaims:
    holder: dict[str, dict[str, object]] = {}

    def fake_verify(
        token: str,
        request: object,
        client_id: str | None = None,
    ) -> dict[str, object]:
        return holder["claims"]

    monkeypatch.setattr("users.serializers.id_token.verify_oauth2_token", fake_verify)

    def _set(**overrides: object) -> dict[str, object]:
        claims: dict[str, object] = {
            "iss": "accounts.google.com",
            "email": "customer@example.com",
            "email_verified": True,
            "given_name": "Ada",
            "family_name": "Lovelace",
        }
        claims.update(overrides)
        holder["claims"] = claims
        return claims

    return _set


def add_guest_item(
    client: APIClient,
    variant: ProductVariant,
    quantity: int = 1,
    token: uuid.UUID | str | None = None,
) -> Response:
    headers: dict[str, str] = {}
    if token is not None:
        headers["HTTP_X_CART_TOKEN"] = str(token)
    return client.post(
        LIST_URL,
        {"product_variant": variant.id, "quantity": quantity},
        format="json",
        **headers,
    )


def get_cart(
    client: APIClient,
    token: uuid.UUID | str | None = None,
) -> Response:
    headers: dict[str, str] = {}
    if token is not None:
        headers["HTTP_X_CART_TOKEN"] = str(token)
    return client.get(CART_URL, **headers)


def login(
    client: APIClient,
    token: uuid.UUID | str | None = None,
) -> Response:
    headers: dict[str, str] = {}
    if token is not None:
        headers["HTTP_X_CART_TOKEN"] = str(token)
    return client.post(
        LOGIN_URL,
        {"email_or_phone": "customer@example.com", "password": "Test1234!"},
        format="json",
        **headers,
    )


def test_guest_post_returns_token_and_get_sees_the_item(
    guest_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)

    created = add_guest_item(guest_client, variant, 2)

    assert created.status_code == 201
    token = created.json()["guest_token"]
    uuid.UUID(token)
    cart = get_cart(guest_client, token)
    assert cart.status_code == 200
    assert cart.json()["guest_token"] == token
    assert cart.json()["items"][0]["product_variant"] == variant.id
    assert cart.json()["items"][0]["quantity"] == 2
    assert ShoppingCart.objects.filter(guest_token=token, user=None).count() == 1


def test_guest_get_without_token_creates_nothing(guest_client: APIClient) -> None:
    response = get_cart(guest_client)

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["guest_token"] is None
    assert ShoppingCart.objects.count() == 0


def test_login_merges_guest_cart_into_the_account(
    guest_client: APIClient,
    api_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)
    token = add_guest_item(guest_client, variant, 2).json()["guest_token"]

    response = login(guest_client, token)

    assert response.status_code == 200
    assert set(response.json()) == {"access", "refresh"}
    assert not ShoppingCart.objects.filter(guest_token=token).exists()
    item = CartItem.objects.get(cart__user=user, product_variant=variant)
    assert item.quantity == 2
    user_cart = api_client.get(CART_URL)
    assert user_cart.json()["items"][0]["quantity"] == 2


def test_login_sums_the_same_variant(
    guest_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=10)
    cart, _ = ShoppingCart.objects.get_or_create(user=user)
    CartItem.objects.create(cart=cart, product_variant=variant, quantity=3)
    token = add_guest_item(guest_client, variant, 2).json()["guest_token"]

    response = login(guest_client, token)

    assert response.status_code == 200
    assert CartItem.objects.get(cart=cart, product_variant=variant).quantity == 5


def test_login_caps_merged_quantity_at_stock(
    guest_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=4)
    cart, _ = ShoppingCart.objects.get_or_create(user=user)
    CartItem.objects.create(cart=cart, product_variant=variant, quantity=3)
    token = add_guest_item(guest_client, variant, 3).json()["guest_token"]

    response = login(guest_client, token)

    assert response.status_code == 200
    assert CartItem.objects.get(cart=cart, product_variant=variant).quantity == 4


def test_login_skips_zero_stock_and_inactive_items(
    guest_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    zero = make_variant(stock=5)
    inactive = make_variant(stock=5, color_name="White")
    token = add_guest_item(guest_client, zero, 1).json()["guest_token"]
    add_guest_item(guest_client, inactive, 1, token=token)
    zero.stock = 0
    zero.save(update_fields=["stock"])
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])

    response = login(guest_client, token)

    assert response.status_code == 200
    assert not CartItem.objects.filter(cart__user=user).exists()
    assert not ShoppingCart.objects.filter(guest_token=token).exists()


def test_google_login_merges_guest_cart(
    guest_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
    google_claims: GoogleClaims,
) -> None:
    google_claims(email=user.email)
    variant = make_variant(stock=5)
    token = add_guest_item(guest_client, variant, 2).json()["guest_token"]

    response = guest_client.post(
        GOOGLE_URL,
        {"token": "x", "accept_terms": True},
        format="json",
        HTTP_X_CART_TOKEN=token,
    )

    assert response.status_code == 200
    assert set(response.json()) == {"access", "refresh"}
    assert CartItem.objects.get(cart__user=user, product_variant=variant).quantity == 2
    assert not ShoppingCart.objects.filter(guest_token=token).exists()


def test_login_without_or_unknown_token_leaves_account_cart(
    guest_client: APIClient,
    user: CustomUser,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)
    cart, _ = ShoppingCart.objects.get_or_create(user=user)
    CartItem.objects.create(cart=cart, product_variant=variant, quantity=1)

    bare = login(guest_client)
    unknown = login(guest_client, uuid.uuid4())

    assert bare.status_code == 200
    assert unknown.status_code == 200
    assert set(bare.json()) == {"access", "refresh"}
    assert CartItem.objects.get(cart=cart, product_variant=variant).quantity == 1


def test_two_guests_do_not_see_each_others_carts(make_variant: MakeVariant) -> None:
    first = APIClient()
    second = APIClient()
    variant = make_variant(stock=5)
    first_token = add_guest_item(first, variant, 1).json()["guest_token"]
    second_token = add_guest_item(second, variant, 2).json()["guest_token"]

    first_cart = get_cart(first, first_token).json()
    second_cart = get_cart(second, second_token).json()

    assert first_token != second_token
    assert first_cart["items"][0]["quantity"] == 1
    assert second_cart["items"][0]["quantity"] == 2
    assert get_cart(first, second_token).json()["items"][0]["quantity"] == 2


def test_authenticated_cart_crud_still_works(
    api_client: APIClient,
    make_variant: MakeVariant,
) -> None:
    variant = make_variant(stock=5)

    created = api_client.post(
        LIST_URL,
        {"product_variant": variant.id, "quantity": 1},
        format="json",
    )
    assert created.status_code == 201
    assert "guest_token" not in created.json()

    listed = api_client.get(CART_URL)
    assert listed.status_code == 200
    assert listed.json()["user"] is not None
    assert listed.json()["items"][0]["quantity"] == 1


def test_cors_preflight_allows_cart_token_header(
    guest_client: APIClient,
    settings: Settings,
) -> None:
    settings.CORS_ALLOWED_ORIGINS = ["http://localhost:3000"]

    response = guest_client.options(
        CART_URL,
        HTTP_ORIGIN="http://localhost:3000",
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-cart-token",
    )

    allowed = response.headers.get("Access-Control-Allow-Headers", "").lower()
    assert "x-cart-token" in allowed
