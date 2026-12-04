from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F
from django.urls import reverse
from django.utils import timezone


class Category(models.Model):
    """CATEGORIES entity: groups products for easier organisation and search."""

    business = models.ForeignKey("businesses.Business", on_delete=models.CASCADE, related_name="categories")
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [models.UniqueConstraint(fields=["business", "name"], name="unique_category_per_business")]

    def __str__(self):
        return self.name


class ProductQuerySet(models.QuerySet):
    def for_business(self, business):
        return self.filter(business=business)

    def active(self):
        return self.filter(is_active=True)

    def low_stock(self):
        """Active products at or below their minimum (reorder) level, including stock-outs."""
        return self.active().filter(quantity__lte=F("reorder_level"))

    def out_of_stock(self):
        return self.active().filter(quantity=0)

    def public(self):
        return self.active().filter(show_on_profile=True)


class Product(models.Model):
    """PRODUCTS entity. `quantity` is only changed through stock transactions."""

    class Unit(models.TextChoices):
        PIECE = "piece", "Piece"
        PACK = "pack", "Pack"
        CARTON = "carton", "Carton"
        CRATE = "crate", "Crate"
        BAG = "bag", "Bag"
        KG = "kg", "Kilogram"
        LITRE = "litre", "Litre"
        METRE = "metre", "Metre"
        YARD = "yard", "Yard"
        ROLL = "roll", "Roll"
        PAIR = "pair", "Pair"
        SET = "set", "Set"

    business = models.ForeignKey("businesses.Business", on_delete=models.CASCADE, related_name="products")
    # RESTRICT: a category with products can't be deleted on its own, but deleting
    # a whole business (which removes its products too) still works.
    category = models.ForeignKey(
        Category, on_delete=models.RESTRICT, related_name="products", null=True, blank=True
    )
    name = models.CharField(max_length=150)
    sku = models.CharField("SKU / code", max_length=50, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.PIECE)
    quantity = models.PositiveIntegerField(default=0, help_text="Current stock. Updated by stock transactions.")
    cost_price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))]
    )
    price = models.DecimalField(
        "selling price", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))]
    )
    reorder_level = models.PositiveIntegerField(
        "minimum stock level",
        default=5,
        help_text="You'll be warned when stock falls to this number or below.",
    )
    image = models.ImageField(upload_to="products/", blank=True)
    show_on_profile = models.BooleanField(
        "show on public profile", default=True, help_text="Customers can see and buy this item."
    )
    is_active = models.BooleanField(default=True, help_text="Inactive products are hidden but keep their history.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["business", "name"])]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("inventory:product_detail", args=[self.pk])

    @property
    def is_out_of_stock(self):
        return self.quantity == 0

    @property
    def is_low_stock(self):
        return self.quantity <= self.reorder_level

    @property
    def stock_status(self):
        if self.is_out_of_stock:
            return "out"
        if self.is_low_stock:
            return "low"
        return "ok"

    @property
    def stock_value(self):
        return self.quantity * self.price

    @property
    def can_buy_online(self):
        return (
            self.is_active
            and self.show_on_profile
            and self.quantity > 0
            and self.price > 0
            and self.business.accept_online_payments
        )

    def whatsapp_url(self):
        return self.business.whatsapp_url(
            f"Hello {self.business.name}, is '{self.name}' available? I saw it on your page."
        )


class StockTransaction(models.Model):
    """STOCK TRANSACTIONS entity: every movement of stock into or out of inventory."""

    class Type(models.TextChoices):
        STOCK_IN = "stock_in", "Stock received"
        RETURN = "return", "Customer return"
        ADJUST_IN = "adjust_in", "Adjustment (add)"
        SALE = "sale", "Sale"
        ISSUE = "issue", "Issued / used"
        DAMAGE = "damage", "Damaged / expired"
        ADJUST_OUT = "adjust_out", "Adjustment (remove)"

    IN_TYPES = {Type.STOCK_IN, Type.RETURN, Type.ADJUST_IN}
    OUT_TYPES = {Type.SALE, Type.ISSUE, Type.DAMAGE, Type.ADJUST_OUT}

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.CASCADE, related_name="stock_transactions"
    )
    # RESTRICT keeps history safe: a product with transactions can't be deleted by itself.
    product = models.ForeignKey(Product, on_delete=models.RESTRICT, related_name="transactions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_transactions",
        help_text="Who recorded it. Empty for online sales made by customers.",
    )
    transaction_type = models.CharField("type", max_length=12, choices=Type.choices)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    balance_after = models.PositiveIntegerField(help_text="Stock left after this transaction.")
    reference = models.CharField(max_length=60, blank=True, help_text="Invoice, receipt or payment reference.")
    note = models.CharField(max_length=255, blank=True)
    date = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["business", "date"])]

    def __str__(self):
        return f"{self.get_transaction_type_display()} · {self.quantity} × {self.product}"

    @property
    def is_stock_in(self):
        return self.transaction_type in self.IN_TYPES

    @property
    def signed_quantity(self):
        return self.quantity if self.is_stock_in else -self.quantity

    @property
    def total_value(self):
        if self.unit_price is None:
            return None
        return self.unit_price * self.quantity
