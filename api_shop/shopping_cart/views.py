from django.db.models import QuerySet
from product_variants.models import ProductVariant
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ViewSet

from .carts import get_cart, get_or_create_cart_for_write
from .models import CartItem, ShoppingCart
from .serializers import CartItemSerializer, ShoppingCartSerializer
from .stock import ensure_quantity_fits_stock

EMPTY_CART: dict[str, object] = {
    "id": None,
    "user": None,
    "guest_token": None,
    "items": [],
    "created_at": None,
    "updated_at": None,
}


def _cart_item_payload(item: CartItem, cart: ShoppingCart) -> dict[str, object]:
    data: dict[str, object] = dict(CartItemSerializer(item).data)
    if cart.guest_token is not None:
        data["guest_token"] = str(cart.guest_token)
    return data


class ShoppingCartViewSet(ViewSet):
    permission_classes = [AllowAny]

    def list(self, request: Request) -> Response:
        cart = get_cart(request)
        if cart is None:
            return Response(EMPTY_CART)

        serializer = ShoppingCartSerializer(cart)
        return Response(serializer.data)


class CartItemViewSet(ModelViewSet):
    serializer_class = CartItemSerializer
    permission_classes = [AllowAny]

    def get_queryset(self) -> QuerySet[CartItem]:
        cart = get_cart(self.request)
        if cart is None:
            return CartItem.objects.none()
        return CartItem.objects.filter(cart=cart).select_related(
            "cart",
            "product_variant",
        )

    def create(
        self,
        request: Request,
        *args: object,
        **kwargs: object,
    ) -> Response:
        cart = get_or_create_cart_for_write(request)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product_variant = serializer.validated_data["product_variant"]
        quantity = serializer.validated_data.get("quantity", 1)

        existing_item = CartItem.objects.filter(
            cart=cart,
            product_variant=product_variant,
        ).first()

        if existing_item is None:
            self._ensure_stock(product_variant, quantity)
            existing_item, created = CartItem.objects.get_or_create(
                cart=cart,
                product_variant=product_variant,
                defaults={"quantity": quantity},
            )
            if created:
                return Response(
                    _cart_item_payload(existing_item, cart),
                    status=status.HTTP_201_CREATED,
                )

        total_quantity = existing_item.quantity + quantity
        self._ensure_stock(product_variant, total_quantity)
        existing_item.quantity = total_quantity
        existing_item.save(update_fields=["quantity", "updated_at"])

        return Response(
            _cart_item_payload(existing_item, cart),
            status=status.HTTP_200_OK,
        )

    def update(
        self,
        request: Request,
        *args: object,
        **kwargs: object,
    ) -> Response:
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)

        variant = serializer.validated_data.get(
            "product_variant",
            instance.product_variant,
        )
        if "quantity" in serializer.validated_data:
            quantity = serializer.validated_data["quantity"]
        else:
            quantity = instance.quantity

        self._ensure_stock(variant, quantity)
        self.perform_update(serializer)

        return Response(serializer.data)

    def partial_update(
        self,
        request: Request,
        *args: object,
        **kwargs: object,
    ) -> Response:
        instance = self.get_object()
        quantity = request.data.get("quantity")

        if quantity == 0:
            instance.delete()
            return Response(
                status=status.HTTP_204_NO_CONTENT,
            )

        return super().partial_update(
            request,
            *args,
            **kwargs,
        )

    def _ensure_stock(self, variant: ProductVariant, quantity: int) -> None:
        variant.refresh_from_db(fields=["stock"])
        ensure_quantity_fits_stock(variant, quantity)
