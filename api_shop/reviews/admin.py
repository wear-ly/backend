from django.contrib import admin

from .models import Review, ReviewMedia


class ReviewMediaInline(admin.TabularInline):
    model = ReviewMedia
    extra = 0
    fields = ("file", "media_type", "sort_order")
    readonly_fields = ("file", "media_type", "sort_order")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "product", "user", "rating", "created_at")
    list_filter = ("rating", "product")
    search_fields = ("user__email", "product__name", "comment")
    list_select_related = ("user", "product")
    inlines = (ReviewMediaInline,)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
