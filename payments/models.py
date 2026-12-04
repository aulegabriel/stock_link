import secrets
from decimal import Decimal

from django.db import models
from django.utils import timezone


def new_reference():
    """Unique, hard-to-guess payment reference, e.g. SL261203A1B2C3D4E5."""
    return f"SL{timezone.now():%y%m%d}{secrets.token_hex(5).upper()}"


class Payment(models.Model):
    """PAYMENTS entity: an online payment for a product or a service."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESSFUL = "successful", "Successful"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    class ItemType(models.TextChoices):
        PRODUCT = "product", "Product"
        SERVICE = "service", "Service"

    business = models.ForeignKey("businesses.Business", on_delete=models.CASCADE, related_name="payments")
    reference = models.CharField(max_length=40, unique=True, default=new_reference, editable=False)
    gateway = models.CharField(max_length=20)
    item_type = models.CharField(max_length=10, choices=ItemType.choices)
    product = models.ForeignKey(
        "inventory.Product", on_delete=models.SET_NULL, null=True, blank=True, related_name="payments"
    )
    service = models.ForeignKey(
        "businesses.Service", on_delete=models.SET_NULL, null=True, blank=True, related_name="payments"
    )
    description = models.CharField(max_length=200, help_text="Item name at the time of payment.")
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="NGN")
    customer_name = models.CharField(max_length=120)
    customer_email = models.EmailField()
    customer_phone = models.CharField(max_length=20)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    transaction = models.ForeignKey(
        "inventory.StockTransaction",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
        help_text="The sale recorded in inventory when this payment succeeded.",
    )
    gateway_order_no = models.CharField(max_length=80, blank=True)
    gateway_response = models.JSONField(default=dict, blank=True)
    needs_attention = models.BooleanField(default=False)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} · {self.amount} · {self.get_status_display()}"

    @property
    def amount_in_kobo(self):
        return int((self.amount * Decimal(100)).quantize(Decimal("1")))

    @property
    def is_final(self):
        return self.status != self.Status.PENDING
