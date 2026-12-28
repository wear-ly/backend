from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group

from users.models import CustomUser, Term, UserTermsAcceptance


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ("id", "email", "first_name", "last_name", "is_staff", "is_active")
    search_fields = ("id", "email", "first_name", "last_name")
    list_filter = ("is_staff", "is_active")
    ordering = ("email",)


    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                    'date_joined',
                ),
            },
        ),
    )


admin.site.register(Term)
admin.site.register(UserTermsAcceptance)
admin.site.unregister(Group)