from django import forms

from core.forms import BootstrapFormMixin


class CheckoutForm(BootstrapFormMixin, forms.Form):
    customer_name = forms.CharField(label="Your full name", max_length=120)
    customer_email = forms.EmailField(label="Email address", help_text="The payment provider may send your receipt here.")
    customer_phone = forms.CharField(label="Phone number", max_length=20)
    quantity = forms.IntegerField(min_value=1, initial=1)

    def __init__(self, *args, max_quantity=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_quantity = max_quantity
        if max_quantity is None:
            del self.fields["quantity"]
        else:
            self.fields["quantity"].max_value = max_quantity
            self.fields["quantity"].widget.attrs.update({"min": 1, "max": max_quantity})

    def clean_quantity(self):
        qty = self.cleaned_data["quantity"]
        if self.max_quantity is not None and qty > self.max_quantity:
            raise forms.ValidationError(f"Only {self.max_quantity} available.")
        return qty
