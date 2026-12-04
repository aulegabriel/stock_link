from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from businesses.models import Business

from .models import Category, Product, StockTransaction
from .services import record_transaction


def make_business(name="Test Shop"):
    return Business.objects.create(name=name, whatsapp="08030000000")


def make_user(business, email, role=User.Role.ADMIN):
    user = User(username=email.split("@")[0], email=email, full_name=email.split("@")[0].title(), role=role,
                business=business)
    user.set_password("Pass@12345")
    user.save()
    return user


class StockServiceTests(TestCase):
    def setUp(self):
        self.business = make_business()
        self.user = make_user(self.business, "owner@test.ng")
        self.product = Product.objects.create(business=self.business, name="Sugar", price=Decimal("1000"),
                                              cost_price=Decimal("800"), reorder_level=5)

    def test_stock_in_increases_quantity_and_records_balance(self):
        txn = record_transaction(product=self.product, transaction_type="stock_in", quantity=20, user=self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 20)
        self.assertEqual(txn.balance_after, 20)
        self.assertEqual(txn.unit_price, Decimal("800"))  # cost price used for stock received

    def test_sale_decreases_quantity(self):
        record_transaction(product=self.product, transaction_type="stock_in", quantity=10)
        txn = record_transaction(product=self.product, transaction_type="sale", quantity=4, user=self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 6)
        self.assertEqual(txn.unit_price, Decimal("1000"))
        self.assertEqual(txn.total_value, Decimal("4000"))

    def test_cannot_take_out_more_than_available(self):
        record_transaction(product=self.product, transaction_type="stock_in", quantity=3)
        with self.assertRaises(ValidationError):
            record_transaction(product=self.product, transaction_type="issue", quantity=5)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 3)
        self.assertEqual(StockTransaction.objects.count(), 1)

    def test_zero_quantity_rejected(self):
        with self.assertRaises(ValidationError):
            record_transaction(product=self.product, transaction_type="stock_in", quantity=0)

    def test_low_stock_detection(self):
        record_transaction(product=self.product, transaction_type="stock_in", quantity=5)
        self.assertIn(self.product, Product.objects.low_stock())
        record_transaction(product=self.product, transaction_type="stock_in", quantity=1)
        self.assertNotIn(self.product, Product.objects.low_stock())


class InventoryViewTests(TestCase):
    def setUp(self):
        self.business = make_business()
        self.admin = make_user(self.business, "admin@test.ng")
        self.staff = make_user(self.business, "staff@test.ng", role=User.Role.STAFF)
        self.category = Category.objects.create(business=self.business, name="Drinks")

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("inventory:dashboard"))
        self.assertRedirects(response, reverse("accounts:login") + "?next=" + reverse("inventory:dashboard"))

    def test_admin_creates_product_with_opening_stock(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("inventory:product_create"), {
            "name": "Malt drink", "category": self.category.pk, "unit": "piece", "price": "450",
            "cost_price": "380", "reorder_level": "10", "opening_stock": "24",
            "show_on_profile": "on", "is_active": "on",
        })
        product = Product.objects.get(name="Malt drink")
        self.assertRedirects(response, product.get_absolute_url())
        self.assertEqual(product.quantity, 24)
        self.assertEqual(product.transactions.get().note, "Opening stock")

    def test_staff_cannot_create_products(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("inventory:product_create"))
        self.assertEqual(response.status_code, 403)

    def test_staff_can_record_sale(self):
        product = Product.objects.create(business=self.business, name="Water", price=Decimal("200"))
        record_transaction(product=product, transaction_type="stock_in", quantity=10)
        self.client.force_login(self.staff)
        response = self.client.post(reverse("inventory:transaction_create") + "?direction=out", {
            "product": product.pk, "transaction_type": "sale", "quantity": "3",
            "date": "2026-12-01T10:00", "direction": "out",
        })
        self.assertEqual(response.status_code, 302)
        product.refresh_from_db()
        self.assertEqual(product.quantity, 7)
        self.assertEqual(product.transactions.latest("id").user, self.staff)

    def test_overselling_shows_form_error(self):
        product = Product.objects.create(business=self.business, name="Water", price=Decimal("200"))
        self.client.force_login(self.staff)
        response = self.client.post(reverse("inventory:transaction_create"), {
            "product": product.pk, "transaction_type": "sale", "quantity": "3", "date": "2026-12-01T10:00",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "in stock")
        self.assertEqual(StockTransaction.objects.count(), 0)

    def test_users_only_see_their_own_business(self):
        other = make_business("Other Shop")
        other_product = Product.objects.create(business=other, name="Secret item", price=Decimal("10"))
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(other_product.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse("inventory:product_list")), "Secret item")

    def test_product_with_history_is_deactivated_not_deleted(self):
        product = Product.objects.create(business=self.business, name="Rice", price=Decimal("7800"))
        record_transaction(product=product, transaction_type="stock_in", quantity=2)
        self.client.force_login(self.admin)
        self.client.post(reverse("inventory:product_delete", args=[product.pk]))
        product.refresh_from_db()
        self.assertFalse(product.is_active)

    def test_reports_and_csv_export(self):
        product = Product.objects.create(business=self.business, name="Rice", price=Decimal("7800"), reorder_level=5)
        record_transaction(product=product, transaction_type="stock_in", quantity=2)
        self.client.force_login(self.staff)
        for name in ("reports:index", "reports:stock", "reports:low_stock", "reports:transactions", "reports:payments"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        csv_response = self.client.get(reverse("reports:stock") + "?export=csv")
        self.assertEqual(csv_response["Content-Type"], "text/csv")
        self.assertIn("Rice", csv_response.content.decode("utf-8-sig"))
        self.assertContains(self.client.get(reverse("reports:low_stock")), "Rice")
