import pytest
from django.urls import reverse

from shopping_cart.models import CartItem

pytestmark = pytest.mark.django_db

LIST_URL = reverse("cart-items-list")


def detail_url(item_id):
    return reverse("cart-items-detail", args=[item_id])


def stock_detail(variant, quantity):
    return (
        f"Not enough stock for {variant.sku}: "
        f"requested {quantity}, available {variant.stock}."
    )


def add_item(client, variant, quantity):
    return client.post(
        LIST_URL,
        {"product_variant": variant.id, "quantity": quantity},
        format="json",
    )


def test_post_above_stock_creates_nothing(api_client, make_variant):
    variant = make_variant(stock=2)

    response = add_item(api_client, variant, 3)

    assert response.status_code == 400
    assert response.json() == {"detail": stock_detail(variant, 3)}
    assert not CartItem.objects.filter(product_variant=variant).exists()
    variant.refresh_from_db()
    assert variant.stock == 2


def test_post_onto_existing_line_rejects_the_sum(api_client, make_variant):
    variant = make_variant(stock=5)
    created = add_item(api_client, variant, 4)
    assert created.status_code == 201

    response = add_item(api_client, variant, 2)

    assert response.status_code == 400
    assert response.json() == {"detail": stock_detail(variant, 6)}
    assert CartItem.objects.get(product_variant=variant).quantity == 4


def test_patch_above_stock_keeps_the_quantity(api_client, make_variant):
    variant = make_variant(stock=5)
    created = add_item(api_client, variant, 2)
    item_id = created.json()["id"]

    response = api_client.patch(
        detail_url(item_id),
        {"quantity": 6},
        format="json",
    )

    assert response.status_code == 400
    assert response.json() == {"detail": stock_detail(variant, 6)}
    assert CartItem.objects.get(pk=item_id).quantity == 2


def test_put_above_stock_keeps_the_quantity(api_client, make_variant):
    variant = make_variant(stock=5)
    created = add_item(api_client, variant, 2)
    item_id = created.json()["id"]

    response = api_client.put(
        detail_url(item_id),
        {"product_variant": variant.id, "quantity": 6},
        format="json",
    )

    assert response.status_code == 400
    assert response.json() == {"detail": stock_detail(variant, 6)}
    assert CartItem.objects.get(pk=item_id).quantity == 2


def test_patch_within_stock(api_client, make_variant):
    variant = make_variant(stock=5)
    created = add_item(api_client, variant, 2)
    item_id = created.json()["id"]

    response = api_client.patch(
        detail_url(item_id),
        {"quantity": 3},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["quantity"] == 3
    assert CartItem.objects.get(pk=item_id).quantity == 3


def test_patch_without_quantity_checks_the_line_against_the_new_variant(
    api_client, make_variant
):
    current = make_variant(stock=10)
    other = make_variant(stock=2, color_name="White")
    created = add_item(api_client, current, 4)
    item_id = created.json()["id"]

    response = api_client.patch(
        detail_url(item_id),
        {"product_variant": other.id},
        format="json",
    )

    assert response.status_code == 400
    assert response.json() == {"detail": stock_detail(other, 4)}
    item = CartItem.objects.get(pk=item_id)
    assert item.product_variant_id == current.id
    assert item.quantity == 4


def test_post_against_zero_stock(api_client, make_variant):
    variant = make_variant(stock=0)

    response = add_item(api_client, variant, 1)

    assert response.status_code == 400
    assert response.json() == {"detail": stock_detail(variant, 1)}
    assert not CartItem.objects.filter(product_variant=variant).exists()


def test_patch_zero_quantity_deletes_the_line(api_client, make_variant):
    variant = make_variant(stock=5)
    created = add_item(api_client, variant, 1)
    item_id = created.json()["id"]

    response = api_client.patch(
        detail_url(item_id),
        {"quantity": 0},
        format="json",
    )

    assert response.status_code == 204
    assert not CartItem.objects.filter(pk=item_id).exists()
    variant.refresh_from_db()
    assert variant.stock == 5
