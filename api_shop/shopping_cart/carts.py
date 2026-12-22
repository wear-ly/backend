import uuid

from rest_framework.request import Request

from .models import ShoppingCart

CART_TOKEN_HEADER = "X-Cart-Token"


def read_guest_token(request: Request) -> uuid.UUID | None:
    raw = request.headers.get(CART_TOKEN_HEADER)
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError, AttributeError):
        return None


def get_cart(request: Request) -> ShoppingCart | None:
    if request.user and request.user.is_authenticated:
        cart, _ = ShoppingCart.objects.get_or_create(user=request.user)
        return cart

    token = read_guest_token(request)
    if token is None:
        return None
    return ShoppingCart.objects.filter(guest_token=token, user__isnull=True).first()


def get_or_create_cart_for_write(request: Request) -> ShoppingCart:
    if request.user and request.user.is_authenticated:
        cart, _ = ShoppingCart.objects.get_or_create(user=request.user)
        return cart

    token = read_guest_token(request)
    if token is not None:
        cart = ShoppingCart.objects.filter(
            guest_token=token,
            user__isnull=True,
        ).first()
        if cart is not None:
            return cart

    return ShoppingCart.objects.create(guest_token=uuid.uuid4())
