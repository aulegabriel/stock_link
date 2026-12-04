from django import forms

from core.forms import BootstrapFormMixin

from .models import Business, Service


class BusinessProfileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Business
        fields = [
            "name",
            "business_type",
            "category",
            "description",
            "logo",
            "address",
            "city",
            "state",
            "phone",
            "whatsapp",
            "email",
            "opening_hours",
            "is_published",
            "accept_online_payments",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class ServiceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Service
        fields = ["name", "description", "price", "price_note", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {"price": "Price (₦)"}
