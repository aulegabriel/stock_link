"""Payment gateway connectors.

The project scope says a suitable gateway is chosen during implementation and
that OPay may be considered. Three connectors are provided and the active one
is picked with PAYMENT_GATEWAY in `.env`:

* demo     – built-in test checkout page, no account needed (for development
             and project defence).
* opay     – OPay Cashier (Express Checkout) API.
* paystack – Paystack Standard checkout API.

Each connector does two things: `initialize` (start a payment and return the
URL the customer is sent to) and `verify` (ask the provider for the real
status). The website never trusts what the browser says; it always verifies.
"""
import hashlib
import hmac
import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal

import requests
from django.conf import settings
from django.urls import reverse

from .models import Payment

logger = logging.getLogger("payments")
TIMEOUT = 30


class GatewayError(Exception):
    """The provider could not be reached or rejected the request."""


@dataclass
class InitResult:
    redirect_url: str
    order_no: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class VerifyResult:
    status: str  # one of Payment.Status values
    amount: Decimal | None = None
    order_no: str = ""
    raw: dict = field(default_factory=dict)


def absolute_url(path):
    return f"{settings.SITE_URL}{path}"


class BaseGateway:
    code = ""
    label = ""

    def is_configured(self):
        return True

    def initialize(self, payment, request=None) -> InitResult:  # pragma: no cover - interface
        raise NotImplementedError

    def verify(self, payment) -> VerifyResult:  # pragma: no cover - interface
        raise NotImplementedError

    def return_url(self, payment):
        return absolute_url(reverse("payments:return", args=[payment.reference]))

    def webhook_url(self):
        return absolute_url(reverse("payments:webhook", args=[self.code]))


class DemoGateway(BaseGateway):
    """Simulated checkout so the full flow can be tested without a merchant account."""

    code = "demo"
    label = "Test checkout"

    def is_configured(self):
        return settings.DEBUG or getattr(settings, "ALLOW_DEMO_PAYMENTS", False)

    def initialize(self, payment, request=None):
        url = reverse("payments:demo_checkout", args=[payment.reference])
        if request is not None:
            url = request.build_absolute_uri(url)
        return InitResult(redirect_url=url, order_no=f"DEMO-{payment.reference}")

    def verify(self, payment):
        outcome = (payment.gateway_response or {}).get("demo_outcome")
        status = {
            "success": Payment.Status.SUCCESSFUL,
            "fail": Payment.Status.FAILED,
            "cancel": Payment.Status.CANCELLED,
        }.get(outcome, Payment.Status.PENDING)
        return VerifyResult(status=status, amount=payment.amount, order_no=payment.gateway_order_no,
                            raw={"demo_outcome": outcome})


class OPayGateway(BaseGateway):
    """OPay Cashier API — https://documentation.opaycheckout.com/cashier-create"""

    code = "opay"
    label = "OPay"
    STATUS_MAP = {
        "SUCCESS": Payment.Status.SUCCESSFUL,
        "FAIL": Payment.Status.FAILED,
        "CLOSE": Payment.Status.CANCELLED,
        "INITIAL": Payment.Status.PENDING,
        "PENDING": Payment.Status.PENDING,
    }

    @property
    def base_url(self):
        host = "https://testapi.opaycheckout.com" if settings.OPAY_SANDBOX else "https://liveapi.opaycheckout.com"
        return f"{host}/api/v1/international"

    def is_configured(self):
        return all([settings.OPAY_MERCHANT_ID, settings.OPAY_PUBLIC_KEY, settings.OPAY_SECRET_KEY])

    def initialize(self, payment, request=None):
        body = {
            "country": "NG",
            "reference": payment.reference,
            "amount": {"total": payment.amount_in_kobo, "currency": payment.currency},
            "returnUrl": self.return_url(payment),
            "callbackUrl": self.webhook_url(),
            "cancelUrl": self.return_url(payment) + "?cancelled=1",
            "customerVisitSource": "BROWSER",
            "expireAt": 30,
            "displayName": payment.business.name[:50],
            "userInfo": {
                "userEmail": payment.customer_email,
                "userId": payment.customer_email,
                "userMobile": payment.customer_phone,
                "userName": payment.customer_name,
            },
            "product": {"name": payment.description[:100], "description": f"{payment.quantity} × {payment.description}"[:200]},
        }
        headers = {
            "Authorization": f"Bearer {settings.OPAY_PUBLIC_KEY}",
            "MerchantId": settings.OPAY_MERCHANT_ID,
            "Content-Type": "application/json",
        }
        data = self._post("/cashier/create", json.dumps(body), headers)
        if data.get("code") != "00000" or not data.get("data", {}).get("cashierUrl"):
            raise GatewayError(data.get("message") or "OPay did not return a checkout link.")
        return InitResult(
            redirect_url=data["data"]["cashierUrl"], order_no=data["data"].get("orderNo", ""), raw=data
        )

    def verify(self, payment):
        body = json.dumps({"country": "NG", "reference": payment.reference}, separators=(",", ":"))
        signature = hmac.new(settings.OPAY_SECRET_KEY.encode(), body.encode(), hashlib.sha512).hexdigest()
        headers = {
            "Authorization": f"Bearer {signature}",
            "MerchantId": settings.OPAY_MERCHANT_ID,
            "Content-Type": "application/json",
        }
        data = self._post("/cashier/status", body, headers)
        if data.get("code") != "00000":
            raise GatewayError(data.get("message") or "Could not confirm the payment with OPay.")
        info = data.get("data", {})
        total = (info.get("amount") or {}).get("total")
        return VerifyResult(
            status=self.STATUS_MAP.get(info.get("status"), Payment.Status.PENDING),
            amount=(Decimal(total) / 100) if total is not None else None,
            order_no=info.get("orderNo", ""),
            raw=data,
        )

    def _post(self, path, body, headers):
        try:
            response = requests.post(self.base_url + path, data=body, headers=headers, timeout=TIMEOUT)
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            logger.exception("OPay request failed")
            raise GatewayError("Could not reach OPay. Please try again.") from exc


class PaystackGateway(BaseGateway):
    """Paystack Standard — https://paystack.com/docs/payments/accept-payments/"""

    code = "paystack"
    label = "Paystack"
    base_url = "https://api.paystack.co"
    STATUS_MAP = {
        "success": Payment.Status.SUCCESSFUL,
        "failed": Payment.Status.FAILED,
        "reversed": Payment.Status.FAILED,
        "abandoned": Payment.Status.CANCELLED,
    }

    def is_configured(self):
        return bool(settings.PAYSTACK_SECRET_KEY)

    @property
    def headers(self):
        return {"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}", "Content-Type": "application/json"}

    def initialize(self, payment, request=None):
        body = {
            "email": payment.customer_email,
            "amount": payment.amount_in_kobo,
            "currency": payment.currency,
            "reference": payment.reference,
            "callback_url": self.return_url(payment),
            "metadata": {
                "business": payment.business.name,
                "item": payment.description,
                "quantity": payment.quantity,
                "customer_name": payment.customer_name,
                "customer_phone": payment.customer_phone,
            },
        }
        try:
            data = requests.post(f"{self.base_url}/transaction/initialize", json=body,
                                 headers=self.headers, timeout=TIMEOUT).json()
        except (requests.RequestException, ValueError) as exc:
            logger.exception("Paystack initialize failed")
            raise GatewayError("Could not reach Paystack. Please try again.") from exc
        if not data.get("status"):
            raise GatewayError(data.get("message") or "Paystack did not return a checkout link.")
        return InitResult(redirect_url=data["data"]["authorization_url"],
                          order_no=data["data"].get("access_code", ""), raw=data)

    def verify(self, payment):
        try:
            data = requests.get(f"{self.base_url}/transaction/verify/{payment.reference}",
                                headers=self.headers, timeout=TIMEOUT).json()
        except (requests.RequestException, ValueError) as exc:
            logger.exception("Paystack verify failed")
            raise GatewayError("Could not confirm the payment with Paystack.") from exc
        if not data.get("status"):
            raise GatewayError(data.get("message") or "Could not confirm the payment with Paystack.")
        info = data.get("data", {})
        amount = info.get("amount")
        return VerifyResult(
            status=self.STATUS_MAP.get(info.get("status"), Payment.Status.PENDING),
            amount=(Decimal(amount) / 100) if amount is not None else None,
            order_no=str(info.get("id", "")),
            raw=data,
        )

    def webhook_signature_valid(self, raw_body, signature):
        expected = hmac.new(settings.PAYSTACK_SECRET_KEY.encode(), raw_body, hashlib.sha512).hexdigest()
        return hmac.compare_digest(expected, signature or "")


GATEWAYS = {g.code: g for g in (DemoGateway, OPayGateway, PaystackGateway)}


def get_gateway(code=None):
    code = (code or settings.PAYMENT_GATEWAY or "demo").lower()
    gateway_class = GATEWAYS.get(code)
    if gateway_class is None:
        raise GatewayError(f"Unknown payment gateway '{code}'.")
    return gateway_class()
