from django.contrib import admin

from shopping_cart.models import CartItem, ShoppingCart


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


@admin.register(ShoppingCart)
class ShoppingCartAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "guest_token", "created_at", "updated_at")
    search_fields = ("user__email", "guest_token")
    inlines = (CartItemInline,)


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "cart",
        "product_variant",
        "quantity",
        "created_at",
        "updated_at",
    )
    search_fields = ("cart__user__email",)
