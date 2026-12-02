from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest

from .models import ProductImage


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "product_variant",
        "media_type",
        "is_main",
        "sort_order",
    )
    search_fields = ("product_variant__sku",)
    list_filter = ("is_main", "media_type")
    readonly_fields = ("created_at", "updated_at", "media_type")
    list_select_related = ("product_variant",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[ProductImage]:
        return super().get_queryset(request).select_related("product_variant")
