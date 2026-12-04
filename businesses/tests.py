from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from inventory.models import Product
from inventory.services import record_transaction

from .models import Business, Service
from .utils import normalize_phone, whatsapp_link


class WhatsAppLinkTests(TestCase):
    def test_nigerian_numbers_are_normalised(self):
        self.assertEqual(normalize_phone("0803 123 4567"), "2348031234567")
        self.assertEqual(normalize_phone("+234 803 123 4567"), "2348031234567")
        self.assertEqual(normalize_phone("8031234567"), "2348031234567")
        self.assertEqual(normalize_phone("002348031234567"), "2348031234567")
        self.assertEqual(normalize_phone(""), "")

    def test_link_has_prefilled_message(self):
        link = whatsapp_link("08031234567", "Hello there & welcome")
        self.assertEqual(link, "https://wa.me/2348031234567?text=Hello%20there%20%26%20welcome")


class PublicPagesTests(TestCase):
    def setUp(self):
        self.shop = Business.objects.create(name="Aondona Plumbing Works", category="plumbing",
                                            business_type="both", whatsapp="08031234503", city="Makurdi")
        self.pipe = Product.objects.create(business=self.shop, name="PVC pipe", price=Decimal("2400"))
        record_transaction(product=self.pipe, transaction_type="stock_in", quantity=10)
        Service.objects.create(business=self.shop, name="Fix leaking pipe", price=Decimal("5000"))

    def test_home_and_directory(self):
        self.assertContains(self.client.get(reverse("core:home")), "Aondona Plumbing Works")
        response = self.client.get(reverse("businesses:directory"), {"category": "plumbing"})
        self.assertContains(response, "Aondona Plumbing Works")
        response = self.client.get(reverse("businesses:directory"), {"q": "leaking"})
        self.assertContains(response, "Aondona Plumbing Works")

    def test_profile_shows_products_services_and_whatsapp(self):
        response = self.client.get(self.shop.get_absolute_url())
        self.assertContains(response, "PVC pipe")
        self.assertContains(response, "Fix leaking pipe")
        self.assertContains(response, "https://wa.me/2348031234503")
        self.assertContains(response, reverse("payments:checkout_product", args=[self.pipe.pk]))

    def test_hidden_profile_returns_404_to_public(self):
        self.shop.is_published = False
        self.shop.save()
        self.assertEqual(self.client.get(self.shop.get_absolute_url()).status_code, 404)


class RegistrationTests(TestCase):
    def test_register_creates_business_and_admin(self):
        response = self.client.post(reverse("accounts:register"), {
            "full_name": "Doosuur Iorliam", "email": "doosuur@example.com", "business_name": "Doosuur Stores",
            "business_type": "products", "category": "retail", "city": "Makurdi", "state": "Benue",
            "whatsapp": "08031234567", "password1": "Strong@Pass2026", "password2": "Strong@Pass2026",
        })
        self.assertRedirects(response, reverse("inventory:dashboard"))
        user = User.objects.get(email="doosuur@example.com")
        self.assertEqual(user.role, User.Role.ADMIN)
        self.assertEqual(user.business.name, "Doosuur Stores")

    def test_login_with_email_or_username(self):
        business = Business.objects.create(name="Shop")
        user = User(username="terver", email="terver@example.com", full_name="Terver", business=business)
        user.set_password("Strong@Pass2026")
        user.save()
        for identifier in ("terver@example.com", "terver"):
            self.client.logout()
            response = self.client.post(reverse("accounts:login"), {"username": identifier, "password": "Strong@Pass2026"})
            self.assertRedirects(response, reverse("inventory:dashboard"))
