from django import forms
from django.utils import timezone

from core.forms import BootstrapFormMixin

from .models import Category, Product, StockTransaction


class CategoryForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        exists = Category.objects.filter(business=self.business, name__iexact=name).exclude(pk=self.instance.pk)
        if exists.exists():
            raise forms.ValidationError("You already have a category with this name.")
        return name


class ProductForm(BootstrapFormMixin, forms.ModelForm):
    opening_stock = forms.IntegerField(
        min_value=0,
        initial=0,
        required=False,
        help_text="How many you have right now. Recorded as a 'Stock received' transaction.",
    )

    class Meta:
        model = Product
        fields = [
            "name",
            "category",
            "sku",
            "unit",
            "cost_price",
            "price",
            "reorder_level",
            "description",
            "image",
            "show_on_profile",
            "is_active",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {"cost_price": "Cost price (₦)", "price": "Selling price (₦)"}

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(business=business)
        self.fields["category"].empty_label = "— No category —"
        if self.instance.pk:
            # Quantity changes only through stock transactions.
            del self.fields["opening_stock"]


class StockTransactionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = StockTransaction
        fields = ["product", "transaction_type", "quantity", "unit_price", "reference", "note", "date"]
        widgets = {
            "date": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "note": forms.TextInput(attrs={"placeholder": "Optional, e.g. supplier name or reason"}),
        }
        labels = {"unit_price": "Unit price (₦)", "transaction_type": "Type of movement"}
        help_texts = {"unit_price": "Leave empty to use the product's price."}

    def __init__(self, *args, business=None, direction=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.for_business(business).active().select_related("category")
        self.fields["product"].label_from_instance = lambda p: f"{p.name} — {p.quantity} in stock"
        self.fields["product"].empty_label = "Select a product…"
        self.fields["quantity"].min_value = 1
        self.fields["quantity"].widget.attrs["min"] = 1
        self.fields["date"].initial = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        self.fields["date"].input_formats = ["%Y-%m-%dT%H:%M"]
        choices = StockTransaction.Type.choices
        if direction == "in":
            choices = [c for c in choices if c[0] in StockTransaction.IN_TYPES]
        elif direction == "out":
            choices = [c for c in choices if c[0] in StockTransaction.OUT_TYPES]
        else:
            choices = [
                ("Stock in", [c for c in choices if c[0] in StockTransaction.IN_TYPES]),
                ("Stock out", [c for c in choices if c[0] in StockTransaction.OUT_TYPES]),
            ]
        self.fields["transaction_type"].choices = choices

    def clean(self):
        cleaned = super().clean()
        product, kind, qty = cleaned.get("product"), cleaned.get("transaction_type"), cleaned.get("quantity")
        if product and kind in StockTransaction.OUT_TYPES and qty and qty > product.quantity:
            self.add_error(
                "quantity",
                f"Only {product.quantity} {product.get_unit_display().lower()}(s) of {product.name} in stock.",
            )
        return cleaned
