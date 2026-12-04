from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils.text import slugify

from businesses.models import Business
from core.forms import BootstrapFormMixin

from .models import User


def unique_username(email):
    base = slugify(email.split("@")[0])[:30] or "user"
    username, n = base, 2
    while User.objects.filter(username=username).exists():
        username = f"{base}{n}"
        n += 1
    return username


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.CharField(
        label="Email or username", widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"})
    )


class RegisterForm(BootstrapFormMixin, forms.Form):
    """Creates a business and its administrator account in one step."""

    full_name = forms.CharField(label="Your full name", max_length=150)
    email = forms.EmailField(label="Email address")
    business_name = forms.CharField(max_length=150)
    business_type = forms.ChoiceField(choices=Business.BusinessType.choices, initial=Business.BusinessType.PRODUCTS)
    category = forms.ChoiceField(label="Business category", choices=Business.Category.choices)
    city = forms.CharField(label="Town / city", max_length=80)
    state = forms.CharField(max_length=80, initial="Benue")
    whatsapp = forms.CharField(label="WhatsApp number", max_length=20, help_text="e.g. 08031234567")
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords don't match.")
        elif p1:
            try:
                validate_password(p1, User(email=cleaned.get("email", ""), full_name=cleaned.get("full_name", "")))
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        business = Business.objects.create(
            name=data["business_name"],
            business_type=data["business_type"],
            category=data["category"],
            city=data["city"],
            state=data["state"],
            whatsapp=data["whatsapp"],
            phone=data["whatsapp"],
            email=data["email"],
        )
        user = User(
            username=unique_username(data["email"]),
            email=data["email"],
            full_name=data["full_name"],
            phone=data["whatsapp"],
            role=User.Role.ADMIN,
            business=business,
        )
        user.set_password(data["password1"])
        user.save()
        return user


class StaffCreateForm(BootstrapFormMixin, forms.ModelForm):
    password = forms.CharField(
        label="Temporary password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Share this with the staff member. They can change it after signing in.",
    )

    class Meta:
        model = User
        fields = ["full_name", "email", "phone", "role"]

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_password(self):
        password = self.cleaned_data["password"]
        validate_password(password)
        return password

    def save(self, business):
        user = super().save(commit=False)
        user.username = unique_username(user.email)
        user.business = business
        user.set_password(self.cleaned_data["password"])
        user.save()
        return user


class StaffUpdateForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "phone", "role", "is_active"]
        labels = {"is_active": "Account active (can sign in)"}


class AccountForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "phone"]

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    pass
