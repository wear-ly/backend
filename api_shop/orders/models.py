import uuid
from datetime import datetime, timedelta

from addons.mixins import TimeStampMixin
from django.conf import settings
from django.db import models
from django.utils import timezone
from product_variants.models import ProductVariant

CHECKOUT_SESSION_TTL = timedelta(hours=1)


def checkout_session_expires_at() -> datetime:
    return timezone.now() + CHECKOUT_SESSION_TTL


class OrderStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    PROCESSING = "PROCESSING", "Processing"
    SHIPPED = "SHIPPED", "Shipped"
    DELIVERED = "DELIVERED", "Delivered"
    CANCELLED = "CANCELLED", "Cancelled"


class Order(TimeStampMixin):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )

    status = models.CharField(
        max_length=20,
        choices=OrderStatus.choices,
        default=OrderStatus.PENDING,
    )

    currency_code = models.CharField(max_length=3)

    total_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=16)
    email = models.EmailField()
    shipping_address = models.CharField(max_length=500)
    comment = models.CharField(max_length=1000, blank=True)

    def __str__(self):
        return f"Order #{self.pk}"

    class Meta:
        verbose_name = "Order"
        verbose_name_plural = "Orders"
        ordering = ["-created_at", "-id"]


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )

    # The variant may be deleted from the catalog later; the order keeps the
    # snapshot below, so history stays intact.
    product_variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
    )

    # Snapshot taken at purchase time: later catalog or price changes
    # must not rewrite an existing order.
    product_name = models.CharField(max_length=255)
    sku = models.CharField(max_length=100)
    size = models.CharField(max_length=20)
    color = models.CharField(max_length=50)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    def __str__(self):
        return f"{self.sku} x {self.quantity}"

    class Meta:
        verbose_name = "Order item"
        verbose_name_plural = "Order items"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="order_item_quantity_gt_0",
            )
        ]


class CheckoutSession(TimeStampMixin):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    product_variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        related_name="checkout_sessions",
    )
    quantity = models.PositiveIntegerField()
    expires_at = models.DateTimeField(default=checkout_session_expires_at)

    def __str__(self) -> str:
        return f"Checkout session {self.pk}"

    class Meta:
        verbose_name = "Checkout session"
        verbose_name_plural = "Checkout sessions"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="checkout_session_quantity_gt_0",
            )
        ]
