import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from profiles.models import Profile

User = get_user_model()


@pytest.fixture
def google_claims(monkeypatch):
    holder = {}

    def fake_verify(token, request, client_id=None):
        return holder["claims"]

    monkeypatch.setattr("users.serializers.id_token.verify_oauth2_token", fake_verify)

    def _set(*drop, **overrides):
        claims = {
            "iss": "accounts.google.com",
            "email": "new.google@example.com",
            "email_verified": True,
            "given_name": "Ada",
            "family_name": "Lovelace",
        }
        claims.update(overrides)
        for key in drop:
            claims.pop(key, None)
        holder["claims"] = claims
        return claims

    return _set


def post_google(client):
    return client.post(
        reverse("google-auth"),
        data={"token": "x", "accept_terms": True},
        content_type="application/json",
    )


@pytest.mark.django_db
def test_new_google_user_gets_profile_names_and_tokens_only(client, google_claims):
    google_claims(
        email="New.Google@Example.com",
        given_name="  Ada  ",
        family_name="Lovelace",
    )

    response = post_google(client)

    assert response.status_code == 200
    assert set(response.json()) == {"access", "refresh"}
    user = User.objects.get(email="new.google@example.com")
    assert user.is_active is True
    assert user.profile.first_name == "Ada"
    assert user.profile.last_name == "Lovelace"

    current = client.get(
        reverse("current-user"),
        HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}",
    )
    assert current.status_code == 200
    body = current.json()
    assert body["first_name"] == "Ada"
    assert body["last_name"] == "Lovelace"
    assert set(body["user"]) == {"id", "email", "is_active"}


@pytest.mark.django_db
def test_existing_active_user_with_empty_profile_gets_names(
    client, user, google_claims
):
    google_claims(email=user.email, given_name="Ivan", family_name="Petrenko")

    response = post_google(client)

    assert response.status_code == 200
    user.profile.refresh_from_db()
    assert user.profile.first_name == "Ivan"
    assert user.profile.last_name == "Petrenko"


@pytest.mark.django_db
def test_existing_profile_names_are_not_overwritten(client, user, google_claims):
    user.profile.first_name = "Saved"
    user.profile.last_name = "Name"
    user.profile.save(update_fields=["first_name", "last_name"])
    google_claims(email=user.email, given_name="Other", family_name="Person")

    response = post_google(client)

    assert response.status_code == 200
    user.profile.refresh_from_db()
    assert user.profile.first_name == "Saved"
    assert user.profile.last_name == "Name"


@pytest.mark.django_db
def test_missing_or_blank_names_leave_profile_empty(client, google_claims):
    google_claims("family_name", email="noname@example.com", given_name="   ")

    response = post_google(client)

    assert response.status_code == 200
    user = User.objects.get(email="noname@example.com")
    assert user.profile.first_name is None
    assert user.profile.last_name is None


@pytest.mark.django_db
def test_name_longer_than_field_is_truncated(client, google_claims):
    limit = Profile._meta.get_field("first_name").max_length
    raw = "A" * (limit + 5)
    google_claims(email="long.name@example.com", given_name=raw, family_name=raw)
    response = post_google(client)

    assert response.status_code == 200
    user = User.objects.get(email="long.name@example.com")
    assert user.profile.first_name == raw[:limit]
    assert user.profile.last_name == raw[:limit]


@pytest.mark.django_db
def test_inactive_user_is_rejected_and_profile_unchanged(client, google_claims):
    user = User.objects.create_user(
        email="off@example.com", password="Test1234!", is_active=False
    )
    user.profile.first_name = "Keep"
    user.profile.save(update_fields=["first_name"])
    google_claims(email=user.email, given_name="Hacker", family_name="Name")

    response = post_google(client)

    assert response.status_code == 400
    assert "User account is disabled." in response.content.decode()
    user.profile.refresh_from_db()
    assert user.profile.first_name == "Keep"
    assert user.profile.last_name is None


@pytest.mark.django_db
def test_token_without_email_returns_400_and_creates_no_user(client, google_claims):
    before = User.objects.count()
    google_claims("email")

    response = post_google(client)

    assert response.status_code == 400
    assert "Email not provided by Google." in response.content.decode()
    assert User.objects.count() == before


@pytest.mark.django_db
@pytest.mark.parametrize("verified", [False, None], ids=["false", "missing"])
def test_unverified_email_does_not_create_user(client, google_claims, verified):
    if verified is None:
        google_claims("email_verified", email="unverified@example.com")
    else:
        google_claims(email="unverified@example.com", email_verified=verified)

    response = post_google(client)

    assert response.status_code == 400
    assert "Email is not verified by Google." in response.content.decode()
    assert "access" not in response.json()
    assert not User.objects.filter(email="unverified@example.com").exists()


@pytest.mark.django_db
def test_unverified_email_does_not_sign_in_existing_user(client, user, google_claims):
    google_claims(email=user.email, email_verified=False, given_name="Hacker")

    response = post_google(client)

    assert response.status_code == 400
    assert "Email is not verified by Google." in response.content.decode()
    assert "access" not in response.json()
    user.profile.refresh_from_db()
    assert user.profile.first_name is None
