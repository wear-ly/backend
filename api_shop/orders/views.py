from currencies.services import resolve_currency_code
from django.db.models import QuerySet
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from product_variants.models import ProductVariant
from rest_framework import mixins, serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from .models import CheckoutSession, Order
from .serializers import (
    CheckoutSessionCreateSerializer,
    CheckoutSessionSerializer,
    OrderCreateSerializer,
    OrderSerializer,
)
from .services import (
    create_checkout_session,
    create_order_from_cart,
    create_order_from_session,
    session_payload,
)

ORDER_EXAMPLE = {
    "id": 1,
    "status": "PENDING",
    "currency_code": "UAH",
    "total_amount": "3000.00",
    "first_name": "Ivan",
    "last_name": "Petrenko",
    "phone": "+380501234567",
    "email": "customer@example.com",
    "shipping_address": "Kyiv, Khreshchatyk St, 1",
    "comment": "Call before delivery",
    "items": [
        {
            "id": 1,
            "product_variant": 1,
            "product_name": "Test T-Shirt",
            "sku": "TEST-TSHIRT-M-BLK",
            "size": "M",
            "color": "Black",
            "unit_price": "1500.00",
            "quantity": 2,
            "line_total": "3000.00",
        }
    ],
    "created_at": "2026-10-27T17:30:00Z",
    "updated_at": "2026-10-27T17:30:00Z",
}

SESSION_EXAMPLE = {
    "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "expires_at": "2026-10-27T18:30:00Z",
    "currency_code": "UAH",
    "product_variant": 1,
    "product_name": "Test T-Shirt",
    "sku": "TEST-TSHIRT-M-BLK",
    "size": "M",
    "color": "Black",
    "quantity": 2,
    "unit_price": "1500.00",
    "line_total": "3000.00",
}


def _request_currency(request: Request) -> str | None:
    raw = request.query_params.get("currency_code")
    return raw if raw else None


@extend_schema_view(
    list=extend_schema(
        summary="List my orders",
        description="Orders of the current user, newest first.",
    ),
    retrieve=extend_schema(
        summary="Get one of my orders",
        description="Other users' orders are not visible (404).",
    ),
    create=extend_schema(
        summary="Place an order from my cart or a Buy Now session",
        description=(
            "Without checkout_session, turns the whole cart of the current "
            "user into an order and empties the cart. With checkout_session, "
            "places an order for that session's single item and leaves the "
            "cart unchanged. Product name, SKU, size, color and unit price "
            "are copied into the order at this moment. Stock is reduced. "
            "Everything happens in one transaction: if any item is "
            "unavailable, has no price in the currency or exceeds the stock, "
            "nothing is changed."
        ),
        request=OrderCreateSerializer,
        responses={
            201: OrderSerializer,
            400: OpenApiResponse(
                description=(
                    "Invalid fields (per-field errors), or the order cannot be "
                    'placed: {"detail": "Cart is empty." | "Checkout session '
                    'is no longer available." | "<SKU> is not available." | '
                    '"<SKU> has no price in UAH." | "Not enough stock for '
                    '<SKU>: requested 5, available 2."}'
                ),
            ),
            401: OpenApiResponse(description="Not authenticated."),
        },
        examples=[
            OpenApiExample(
                "Place an order",
                value={
                    "first_name": "Ivan",
                    "last_name": "Petrenko",
                    "phone": "+380501234567",
                    "shipping_address": "Kyiv, Khreshchatyk St, 1",
                    "comment": "Call before delivery",
                    "currency_code": "UAH",
                },
                request_only=True,
            ),
            OpenApiExample(
                "Created order",
                value=ORDER_EXAMPLE,
                response_only=True,
                status_codes=["201"],
            ),
        ],
    ),
)
class OrderViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self) -> QuerySet[Order]:
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()

        return Order.objects.filter(user=self.request.user).prefetch_related("items")

    def create(
        self,
        request: Request,
        *args: object,
        **kwargs: object,
    ) -> Response:
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        if data.get("checkout_session") is not None:
            order = create_order_from_session(request.user, data)
        else:
            order = create_order_from_cart(request.user, data)

        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema_view(
    create=extend_schema(
        summary="Start Buy Now checkout for one item",
        description=(
            "Creates a one-hour checkout session for a single product variant. "
            "The cart is not changed and stock is not reserved. Guests may "
            "create a session; placing the order still requires authentication."
        ),
        request=CheckoutSessionCreateSerializer,
        responses={
            201: CheckoutSessionSerializer,
            400: OpenApiResponse(
                description=(
                    "Invalid fields, or the item cannot be bought: "
                    '{"detail": "<SKU> is not available." | "<SKU> has no '
                    'price in UAH." | "Not enough stock for <SKU>: requested '
                    '5, available 2."}'
                ),
            ),
        },
        examples=[
            OpenApiExample(
                "Start Buy Now",
                value={"product_variant": 1, "quantity": 2, "currency_code": "UAH"},
                request_only=True,
            ),
            OpenApiExample(
                "Checkout session",
                value=SESSION_EXAMPLE,
                response_only=True,
                status_codes=["201"],
            ),
        ],
    ),
    retrieve=extend_schema(
        summary="Get a Buy Now checkout session",
        description=(
            "Returns the session line for the checkout page. Unknown or "
            "expired sessions return 404."
        ),
        parameters=[
            OpenApiParameter(
                name="currency_code",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Currency to price the session in, e.g. UAH.",
            )
        ],
        responses={
            200: CheckoutSessionSerializer,
            404: OpenApiResponse(description="Unknown or expired session."),
        },
    ),
)
class CheckoutSessionViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    serializer_class = CheckoutSessionSerializer
    permission_classes = [AllowAny]
    pagination_class = None
    lookup_field = "pk"

    def get_queryset(self) -> QuerySet[CheckoutSession]:
        if getattr(self, "swagger_fake_view", False):
            return CheckoutSession.objects.none()

        return CheckoutSession.objects.filter(expires_at__gt=timezone.now())

    def create(
        self,
        request: Request,
        *args: object,
        **kwargs: object,
    ) -> Response:
        serializer = CheckoutSessionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        variant = ProductVariant.objects.filter(
            pk=serializer.validated_data["product_variant"]
        ).first()
        if variant is None:
            raise serializers.ValidationError(
                {"product_variant": "Invalid product variant."}
            )

        raw_currency = serializer.validated_data.get("currency_code")
        currency_code = resolve_currency_code(
            raw_currency if isinstance(raw_currency, str) else None
        )
        session = create_checkout_session(
            variant,
            serializer.validated_data["quantity"],
            currency_code,
        )
        payload = session_payload(session, currency_code)
        return Response(
            CheckoutSessionSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )

    def retrieve(
        self,
        request: Request,
        *args: object,
        **kwargs: object,
    ) -> Response:
        session = self.get_object()
        payload = session_payload(
            session,
            resolve_currency_code(_request_currency(request)),
        )
        return Response(CheckoutSessionSerializer(payload).data)
