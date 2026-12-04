from django.contrib import admin

from .models import Business, Service


class ServiceInline(admin.TabularInline):
    model = Service
    extra = 0


@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "business_type", "city", "whatsapp", "is_published", "created_at")
    list_filter = ("category", "business_type", "is_published", "state")
    search_fields = ("name", "description", "city", "whatsapp", "phone")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ServiceInline]


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "business", "price", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "business__name")
