from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator
from orders.models import Order, OrderItem, OrderStatus
from rest_framework.test import APIClient

from reviews.models import MediaType, Review, ReviewMedia
from reviews.utils import IMAGE_MAX_BYTES, VIDEO_MAX_BYTES

pytestmark = pytest.mark.django_db

User = get_user_model()


def reviews_url():
    return reverse("review-list")


@pytest.fixture
def local_media(tmp_path):
    field = ReviewMedia._meta.get_field("file")
    original = field.storage
    field.storage = FileSystemStorage(location=tmp_path)
    yield
    field.storage = original


def uploaded(name, content=b"file-bytes"):
    return SimpleUploadedFile(name, content)


def deliver(user, variant, status=OrderStatus.DELIVERED):
    order = Order.objects.create(
        user=user,
        status=status,
        currency_code="UAH",
        total_amount=Decimal("100.00"),
        first_name="Ivan",
        last_name="Petrenko",
        phone="+380501234567",
        email=user.email,
        shipping_address="Kyiv, Khreshchatyk St, 1",
    )
    OrderItem.objects.create(
        order=order,
        product_variant=variant,
        product_name=variant.product.name,
        sku=variant.sku,
        size="M",
        color="Black",
        unit_price=Decimal("100.00"),
        quantity=1,
        line_total=Decimal("100.00"),
    )
    return order


def post_review(client, product, **extra):
    payload = {
        "product": product.id,
        "rating": 5,
        "comment": "Very nice hoodie",
        **extra,
    }
    return client.post(reviews_url(), payload, format="multipart")


def test_rating_must_be_between_1_and_5(user, make_variant):
    product = make_variant().product
    review = Review(user=user, product=product, rating=0, comment="Too low")

    with pytest.raises(ValidationError):
        review.full_clean()

    review.rating = 6
    with pytest.raises(ValidationError):
        review.full_clean()


def test_one_review_per_user_and_product(user, make_variant):
    product = make_variant().product
    Review.objects.create(user=user, product=product, rating=5, comment="First")

    with pytest.raises(IntegrityError):
        Review.objects.create(user=user, product=product, rating=4, comment="Second")


def test_create_requires_authentication(make_variant):
    response = post_review(APIClient(), make_variant().product)

    assert response.status_code == 401


@pytest.mark.parametrize("status", [OrderStatus.PENDING, OrderStatus.SHIPPED])
def test_undelivered_order_cannot_review(api_client, user, make_variant, status):
    variant = make_variant()
    deliver(user, variant, status=status)

    response = post_review(api_client, variant.product)

    assert response.status_code == 403
    assert response.json()["code"] == "review_not_allowed"
    assert Review.objects.count() == 0


def test_delivered_order_for_another_product_cannot_review(
    api_client, user, make_variant
):
    deliver(user, make_variant())

    response = post_review(api_client, make_variant().product)

    assert response.status_code == 403
    assert response.json()["code"] == "review_not_allowed"


def test_someone_elses_delivered_order_cannot_review(
    api_client, other_user, make_variant
):
    variant = make_variant()
    deliver(other_user, variant)

    response = post_review(api_client, variant.product)

    assert response.status_code == 403
    assert response.json()["code"] == "review_not_allowed"


def test_buyer_can_leave_one_text_review(api_client, user, make_variant):
    variant = make_variant()
    deliver(user, variant)

    response = post_review(api_client, variant.product)

    assert response.status_code == 201
    body = response.json()
    assert body["author"] == "Customer"
    assert body["rating"] == 5
    assert body["comment"] == "Very nice hoodie"
    assert body["media"] == []
    assert user.email not in response.content.decode()
    assert Review.objects.get().user == user


def test_json_review_without_files(api_client, user, make_variant):
    variant = make_variant()
    deliver(user, variant)

    response = api_client.post(
        reviews_url(),
        {"product": variant.product_id, "rating": 4, "comment": "Good"},
        format="json",
    )

    assert response.status_code == 201
    assert response.json()["media"] == []


def test_duplicate_review_is_rejected(api_client, user, make_variant):
    variant = make_variant()
    deliver(user, variant)
    assert post_review(api_client, variant.product).status_code == 201

    response = post_review(api_client, variant.product)

    assert response.status_code == 400
    assert Review.objects.count() == 1


@pytest.mark.parametrize("rating", [0, 6])
def test_rating_outside_1_to_5_is_rejected(api_client, user, make_variant, rating):
    variant = make_variant()
    deliver(user, variant)

    response = post_review(api_client, variant.product, rating=rating)

    assert response.status_code == 400
    assert Review.objects.count() == 0


def test_five_photos_and_one_video_are_stored_in_order(
    api_client, user, make_variant, local_media
):
    variant = make_variant()
    deliver(user, variant)
    photos = [uploaded(f"shot-{index}.png") for index in range(5)]

    response = post_review(
        api_client,
        variant.product,
        photos=photos,
        video=uploaded("clip.mp4"),
    )

    assert response.status_code == 201
    media = response.json()["media"]
    assert [item["media_type"] for item in media] == ["image"] * 5 + ["video"]
    assert [item["sort_order"] for item in media] == [0, 1, 2, 3, 4, 0]
    assert "/image/" in media[0]["url"]
    assert "/video/" in media[-1]["url"]

    listed = APIClient().get(reviews_url(), {"product": variant.product_id})
    assert listed.status_code == 200
    assert listed.json()["results"][0]["media"] == media


def test_sixth_photo_is_rejected(api_client, user, make_variant, local_media):
    variant = make_variant()
    deliver(user, variant)

    response = post_review(
        api_client,
        variant.product,
        photos=[uploaded(f"shot-{index}.png") for index in range(6)],
    )

    assert response.status_code == 400
    assert response.json()["code"] == "review_media_limit"
    assert Review.objects.count() == 0
    assert ReviewMedia.objects.count() == 0


def test_second_video_is_rejected(api_client, user, make_variant, local_media):
    variant = make_variant()
    deliver(user, variant)

    response = post_review(
        api_client,
        variant.product,
        video=[uploaded("one.mp4"), uploaded("two.mp4")],
    )

    assert response.status_code == 400
    assert response.json()["code"] == "review_media_limit"
    assert Review.objects.count() == 0


@pytest.mark.parametrize(
    ("field", "name"),
    [("photos", "anim.gif"), ("video", "clip.avi")],
)
def test_unsupported_media_type_is_rejected(
    api_client, user, make_variant, local_media, field, name
):
    variant = make_variant()
    deliver(user, variant)
    extra = {field: [uploaded(name)] if field == "photos" else uploaded(name)}

    response = post_review(api_client, variant.product, **extra)

    assert response.status_code == 400
    assert "Allowed files" in response.content.decode()
    assert Review.objects.count() == 0
    assert ReviewMedia.objects.count() == 0


def test_oversized_photo_and_video_are_rejected(
    api_client, user, make_variant, local_media
):
    variant = make_variant()
    deliver(user, variant)

    photo = post_review(
        api_client,
        variant.product,
        photos=[uploaded("huge.png", b"x" * (IMAGE_MAX_BYTES + 1))],
    )
    video = post_review(
        api_client,
        variant.product,
        video=uploaded("huge.mp4", b"x" * (VIDEO_MAX_BYTES + 1)),
    )

    assert photo.status_code == 400
    assert video.status_code == 400
    assert "File is too large." in photo.content.decode()
    assert "File is too large." in video.content.decode()
    assert Review.objects.count() == 0


def test_storage_failure_rolls_back_the_review(
    api_client, user, make_variant, local_media, monkeypatch
):
    variant = make_variant()
    deliver(user, variant)
    original = ReviewMedia.save
    calls = {"n": 0}

    def flaky(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("storage down")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(ReviewMedia, "save", flaky)

    with pytest.raises(RuntimeError):
        post_review(
            api_client,
            variant.product,
            photos=[uploaded("a.png"), uploaded("b.png")],
        )

    assert Review.objects.count() == 0
    assert ReviewMedia.objects.count() == 0


def test_list_requires_a_product():
    assert APIClient().get(reviews_url()).status_code == 400


def test_list_rejects_a_non_integer_product():
    response = APIClient().get(reviews_url(), {"product": "abc"})

    assert response.status_code == 400


def test_list_reports_average_and_distribution(user, other_user, make_variant):
    product = make_variant().product
    third = User.objects.create_user(
        email="third@example.com",
        password="Test1234!",
        is_active=True,
    )
    Review.objects.create(user=user, product=product, rating=5, comment="Great")
    Review.objects.create(user=other_user, product=product, rating=4, comment="Fine")
    Review.objects.create(user=third, product=product, rating=4, comment="Ok")
    user.profile.first_name = "Maria"
    user.profile.last_name = "S."
    user.profile.save()

    response = APIClient().get(reviews_url(), {"product": product.id})

    assert response.status_code == 200
    body = response.json()
    assert body["reviews_count"] == 3
    assert body["count"] == 3
    assert body["average_rating"] == 4.3
    assert body["rating_distribution"] == {
        "1": 0,
        "2": 0,
        "3": 0,
        "4": 2,
        "5": 1,
    }
    authors = {item["author"] for item in body["results"]}
    assert "Maria S." in authors
    assert user.email not in response.content.decode()
    assert other_user.email not in response.content.decode()


def test_product_without_reviews_has_an_empty_summary(make_variant):
    product = make_variant().product

    response = APIClient().get(reviews_url(), {"product": product.id})

    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["average_rating"] is None
    assert body["reviews_count"] == 0
    assert body["rating_distribution"] == {
        "1": 0,
        "2": 0,
        "3": 0,
        "4": 0,
        "5": 0,
    }


def test_list_is_paginated(make_variant):
    product = make_variant().product
    for index in range(16):
        buyer = User.objects.create_user(
            email=f"buyer{index}@example.com",
            password="Test1234!",
            is_active=True,
        )
        Review.objects.create(
            user=buyer,
            product=product,
            rating=(index % 5) + 1,
            comment=f"Review {index}",
        )

    response = APIClient().get(reviews_url(), {"product": product.id})

    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) == 15
    assert body["next"]
    assert body["reviews_count"] == 16


def test_deleting_user_deletes_their_review_and_media_file(
    user, other_user, make_variant, local_media
):
    product = make_variant().product
    review = Review.objects.create(
        user=user,
        product=product,
        rating=5,
        comment="Great",
    )
    kept = Review.objects.create(
        user=other_user,
        product=product,
        rating=4,
        comment="Still here",
    )
    media = ReviewMedia(
        review=review,
        media_type=MediaType.IMAGE,
        sort_order=0,
        file=uploaded("shot.png"),
    )
    media.save()
    stored_name = media.file.name
    storage = ReviewMedia._meta.get_field("file").storage
    assert storage.exists(stored_name)

    user.delete()

    assert not Review.objects.filter(pk=review.pk).exists()
    assert not ReviewMedia.objects.filter(pk=media.pk).exists()
    assert not storage.exists(stored_name)
    assert Review.objects.filter(pk=kept.pk).exists()


def test_reviews_are_documented_in_swagger_schema():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    path = schema["paths"]["/api/reviews/"]

    assert {"get", "post"} <= set(path)
    assert {"200", "400"} <= set(path["get"]["responses"])
    assert {"201", "400", "401", "403"} <= set(path["post"]["responses"])

    content = path["post"]["requestBody"]["content"]
    assert set(content) == {"multipart/form-data"}
    create = schema["components"]["schemas"]["ReviewCreate"]
    assert create["properties"]["photos"]["items"]["format"] == "binary"
    assert create["properties"]["video"]["format"] == "binary"
