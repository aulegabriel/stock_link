from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("reference", "business", "description", "amount", "status", "gateway", "customer_name", "created_at")
    list_filter = ("status", "gateway", "item_type", "needs_attention", "business")
    search_fields = ("reference", "customer_name", "customer_email", "customer_phone", "description")
    readonly_fields = ("reference", "gateway_response", "created_at", "updated_at", "paid_at")
    date_hierarchy = "created_at"
