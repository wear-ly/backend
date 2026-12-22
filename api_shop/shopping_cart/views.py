from product_variants.models import ProductVariant
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ViewSet

from .models import CartItem, ShoppingCart
from .serializers import CartItemSerializer, ShoppingCartSerializer
from .stock import ensure_quantity_fits_stock


class ShoppingCartViewSet(ViewSet):
    permission_classes = [IsAuthenticated]

    def list(self, request):
        cart, _ = ShoppingCart.objects.get_or_create(
            user=request.user,
        )

        serializer = ShoppingCartSerializer(cart)
        return Response(serializer.data)


class CartItemViewSet(ModelViewSet):
    serializer_class = CartItemSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CartItem.objects.filter(
            cart__user=self.request.user,
        ).select_related("cart", "product_variant")

    def create(self, request, *args, **kwargs):
        cart, _ = ShoppingCart.objects.get_or_create(
            user=request.user,
        )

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
                    self.get_serializer(existing_item).data,
                    status=status.HTTP_201_CREATED,
                )

        total_quantity = existing_item.quantity + quantity
        self._ensure_stock(product_variant, total_quantity)
        existing_item.quantity = total_quantity
        existing_item.save(update_fields=["quantity", "updated_at"])

        return Response(
            self.get_serializer(existing_item).data,
            status=status.HTTP_200_OK,
        )

    def update(self, request, *args, **kwargs):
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

    def partial_update(self, request, *args, **kwargs):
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
