from addons.mixins import TimeStampMixin
from django.db import models
from product_variants.models import ProductVariant


class Currency(TimeStampMixin):
    product_variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        related_name="currencies",
    )

    currency_code = models.CharField(max_length=3)

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )

    def __str__(self):
        return f"{self.currency_code} - {self.amount}"

    class Meta:
        verbose_name = "Currency"
        verbose_name_plural = "Currencies"
        ordering = ["-created_at"]

        indexes = [
            models.Index(fields=["amount"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name="currency_amount_non_negative",
            ),
        ]


class ExchangeRate(models.Model):
    from_currency = models.CharField(max_length=3)
    to_currency = models.CharField(max_length=3)
    rate = models.DecimalField(max_digits=12, decimal_places=4)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["from_currency", "to_currency"],
                name="unique_exchange_rate_pair",
            ),
            models.CheckConstraint(
                condition=models.Q(rate__gt=0),
                name="exchange_rate_positive",
            ),
        ]

    def __str__(self):
        return f"{self.from_currency}/{self.to_currency}: {self.rate}"
