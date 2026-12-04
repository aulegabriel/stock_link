from django.contrib import admin

from .models import Category, Product, StockTransaction


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "business")
    list_filter = ("business",)
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "business", "category", "quantity", "reorder_level", "price", "is_active")
    list_filter = ("business", "is_active", "show_on_profile")
    search_fields = ("name", "sku")
    readonly_fields = ("quantity",)


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = ("date", "business", "product", "transaction_type", "quantity", "balance_after", "user")
    list_filter = ("business", "transaction_type")
    search_fields = ("product__name", "reference", "note")
    date_hierarchy = "date"

    def has_change_permission(self, request, obj=None):
        return False  # history is read-only; corrections are made with adjustments

    def has_add_permission(self, request):
        return False
