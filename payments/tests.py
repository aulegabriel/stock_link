import hashlib
import hmac
import json
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from businesses.models import Business, Service
from inventory.models import Product, StockTransaction
from inventory.services import record_transaction

from .gateways import OPayGateway, VerifyResult
from .models import Payment
from .services import apply_verification

CUSTOMER = {"customer_name": "Ene Ochai", "customer_email": "ene@example.com", "customer_phone": "08061112233"}


@override_settings(PAYMENT_GATEWAY="demo", DEBUG=True)
class DemoPaymentFlowTests(TestCase):
    def setUp(self):
        self.business = Business.objects.create(name="Wurukum Store", whatsapp="08030000000")
        self.product = Product.objects.create(business=self.business, name="Rice 5kg", price=Decimal("7800"))
        record_transaction(product=self.product, transaction_type="stock_in", quantity=5)

    def _checkout(self, qty=2):
        response = self.client.post(reverse("payments:checkout_product", args=[self.product.pk]),
                                    {**CUSTOMER, "quantity": qty})
        payment = Payment.objects.latest("id")
        self.assertRedirects(response, "http://testserver" + reverse("payments:demo_checkout", args=[payment.reference]),
                             fetch_redirect_response=False)
        return payment

    def test_successful_payment_records_sale_and_reduces_stock(self):
        payment = self._checkout(qty=2)
        self.assertEqual(payment.amount, Decimal("15600"))
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.client.post(reverse("payments:demo_checkout", args=[payment.reference]), {"outcome": "success"})
        payment.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCESSFUL)
        self.assertEqual(self.product.quantity, 3)
        self.assertEqual(payment.transaction.transaction_type, StockTransaction.Type.SALE)
        self.assertEqual(payment.transaction.reference, payment.reference)
        receipt = self.client.get(reverse("payments:receipt", args=[payment.reference]))
        self.assertContains(receipt, "Payment successful")

    def test_failed_payment_leaves_stock_unchanged(self):
        payment = self._checkout()
        self.client.post(reverse("payments:demo_checkout", args=[payment.reference]), {"outcome": "fail"})
        payment.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(self.product.quantity, 5)

    def test_confirmation_is_processed_only_once(self):
        payment = self._checkout(qty=1)
        result = VerifyResult(status=Payment.Status.SUCCESSFUL, amount=payment.amount)
        apply_verification(payment, result)
        apply_verification(payment, result)  # e.g. webhook arrives after the return page
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 4)
        self.assertEqual(StockTransaction.objects.filter(transaction_type="sale").count(), 1)

    def test_cannot_order_more_than_in_stock(self):
        response = self.client.post(reverse("payments:checkout_product", args=[self.product.pk]),
                                    {**CUSTOMER, "quantity": 9})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Payment.objects.exists())

    def test_paid_but_out_of_stock_is_flagged(self):
        payment = self._checkout(qty=2)
        record_transaction(product=self.product, transaction_type="sale", quantity=5)  # sold in the shop meanwhile
        apply_verification(payment, VerifyResult(status=Payment.Status.SUCCESSFUL, amount=payment.amount))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCESSFUL)
        self.assertTrue(payment.needs_attention)
        self.assertIsNone(payment.transaction)

    def test_underpayment_is_rejected(self):
        payment = self._checkout(qty=1)
        apply_verification(payment, VerifyResult(status=Payment.Status.SUCCESSFUL, amount=Decimal("100")))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertTrue(payment.needs_attention)

    def test_service_payment(self):
        service = Service.objects.create(business=self.business, name="Delivery", price=Decimal("1500"))
        self.client.post(reverse("payments:checkout_service", args=[service.pk]), CUSTOMER)
        payment = Payment.objects.latest("id")
        self.assertEqual(payment.item_type, Payment.ItemType.SERVICE)
        self.assertEqual(payment.amount, Decimal("1500"))


@override_settings(PAYMENT_GATEWAY="demo", DEBUG=False, ALLOW_DEMO_PAYMENTS=False)
class DemoGatewaySafetyTests(TestCase):
    def test_demo_checkout_disabled_in_production(self):
        business = Business.objects.create(name="Shop")
        product = Product.objects.create(business=business, name="Item", price=Decimal("100"))
        record_transaction(product=product, transaction_type="stock_in", quantity=5)
        response = self.client.get(reverse("payments:checkout_product", args=[product.pk]))
        self.assertRedirects(response, business.get_absolute_url())


@override_settings(OPAY_MERCHANT_ID="256000", OPAY_PUBLIC_KEY="OPAYPUB", OPAY_SECRET_KEY="OPAYPRV", OPAY_SANDBOX=True,
                   SITE_URL="https://shop.example.com")
class OPayGatewayTests(TestCase):
    def setUp(self):
        business = Business.objects.create(name="Shop")
        self.payment = Payment.objects.create(
            business=business, gateway="opay", item_type="product", description="Rice", quantity=1,
            unit_price=Decimal("7800.50"), amount=Decimal("7800.50"), **CUSTOMER)

    @mock.patch("payments.gateways.requests.post")
    def test_initialize_sends_amount_in_kobo(self, post):
        post.return_value.json.return_value = {
            "code": "00000", "message": "SUCCESSFUL",
            "data": {"orderNo": "2110", "cashierUrl": "https://sandboxcashier.opaycheckout.com/x", "status": "INITIAL"},
        }
        result = OPayGateway().initialize(self.payment)
        self.assertEqual(result.redirect_url, "https://sandboxcashier.opaycheckout.com/x")
        url = post.call_args.args[0]
        body = json.loads(post.call_args.kwargs["data"])
        self.assertEqual(url, "https://testapi.opaycheckout.com/api/v1/international/cashier/create")
        self.assertEqual(body["amount"], {"total": 780050, "currency": "NGN"})
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer OPAYPUB")
        self.assertTrue(body["returnUrl"].startswith("https://shop.example.com/pay/return/"))

    @mock.patch("payments.gateways.requests.post")
    def test_status_query_is_signed_with_secret_key(self, post):
        post.return_value.json.return_value = {
            "code": "00000", "data": {"status": "SUCCESS", "orderNo": "2110", "amount": {"total": 780050, "currency": "NGN"}},
        }
        result = OPayGateway().verify(self.payment)
        body = post.call_args.kwargs["data"]
        expected = hmac.new(b"OPAYPRV", body.encode(), hashlib.sha512).hexdigest()
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], f"Bearer {expected}")
        self.assertEqual(result.status, Payment.Status.SUCCESSFUL)
        self.assertEqual(result.amount, Decimal("7800.50"))
