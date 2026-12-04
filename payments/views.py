import json
import logging

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required, business_required
from businesses.models import Service
from businesses.utils import whatsapp_link
from inventory.models import Product

from .forms import CheckoutForm
from .gateways import GatewayError, PaystackGateway, get_gateway
from .models import Payment
from .services import apply_verification

logger = logging.getLogger("payments")


# ------------------------------------------------------------ customer pages
def _start_payment(request, *, business, item_type, description, unit_price, product=None, service=None, form):
    gateway = get_gateway()
    quantity = form.cleaned_data.get("quantity", 1)
    payment = Payment.objects.create(
        business=business,
        gateway=gateway.code,
        item_type=item_type,
        product=product,
        service=service,
        description=description,
        quantity=quantity,
        unit_price=unit_price,
        amount=unit_price * quantity,
        customer_name=form.cleaned_data["customer_name"],
        customer_email=form.cleaned_data["customer_email"],
        customer_phone=form.cleaned_data["customer_phone"],
    )
    try:
        result = gateway.initialize(payment, request)
    except GatewayError as exc:
        payment.status = Payment.Status.FAILED
        payment.note = str(exc)
        payment.save(update_fields=["status", "note", "updated_at"])
        messages.error(request, f"We couldn't start the payment: {exc}")
        return None
    payment.gateway_order_no = result.order_no
    if result.raw:
        payment.gateway_response = result.raw
    payment.save(update_fields=["gateway_order_no", "gateway_response", "updated_at"])
    return redirect(result.redirect_url)


def checkout_product(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("business"), pk=pk, is_active=True, show_on_profile=True,
        business__is_published=True,
    )
    gateway = get_gateway()
    if not product.can_buy_online or not gateway.is_configured():
        messages.info(request, "This item can't be paid for online right now. Please contact the business on WhatsApp.")
        return redirect(product.business)
    form = CheckoutForm(request.POST or None, max_quantity=product.quantity)
    if request.method == "POST" and form.is_valid():
        response = _start_payment(
            request, business=product.business, item_type=Payment.ItemType.PRODUCT,
            description=product.name, unit_price=product.price, product=product, form=form,
        )
        if response:
            return response
    return render(request, "payments/checkout.html", {
        "form": form, "business": product.business, "item": product, "item_type": "product",
        "unit_price": product.price, "gateway": gateway,
    })


def checkout_service(request, pk):
    service = get_object_or_404(Service.objects.select_related("business"), pk=pk, is_active=True,
                                business__is_published=True)
    gateway = get_gateway()
    if not service.can_pay_online or not gateway.is_configured():
        messages.info(request, "This service can't be paid for online right now. Please contact the provider on WhatsApp.")
        return redirect(service.business)
    form = CheckoutForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        response = _start_payment(
            request, business=service.business, item_type=Payment.ItemType.SERVICE,
            description=service.name, unit_price=service.price, service=service, form=form,
        )
        if response:
            return response
    return render(request, "payments/checkout.html", {
        "form": form, "business": service.business, "item": service, "item_type": "service",
        "unit_price": service.price, "gateway": gateway,
    })


def payment_return(request, reference):
    """Customer comes back from the payment page; confirm with the provider."""
    payment = get_object_or_404(Payment, reference=reference)
    if payment.status == Payment.Status.PENDING:
        gateway = get_gateway(payment.gateway)
        try:
            result = gateway.verify(payment)
            apply_verification(payment, result)
        except GatewayError as exc:
            messages.warning(request, f"We couldn't confirm the payment yet ({exc}). Refresh this page in a moment.")
    return redirect("payments:receipt", reference=reference)


def receipt(request, reference):
    payment = get_object_or_404(Payment.objects.select_related("business"), reference=reference)
    business = payment.business
    if payment.status == Payment.Status.SUCCESSFUL:
        text = (f"Hello {business.name}, I have paid ₦{payment.amount:,.2f} for {payment.quantity} × "
                f"{payment.description}. Payment reference: {payment.reference}.")
    else:
        text = f"Hello {business.name}, I need help with my payment. Reference: {payment.reference}."
    return render(request, "payments/receipt.html", {
        "payment": payment, "business": business, "whatsapp_url": business.whatsapp_url(text),
    })


def demo_checkout(request, reference):
    """Simulated provider page used when PAYMENT_GATEWAY=demo."""
    payment = get_object_or_404(Payment.objects.select_related("business"), reference=reference, gateway="demo")
    gateway = get_gateway("demo")
    if not gateway.is_configured():
        raise Http404("Demo payments are switched off.")
    if payment.is_final:
        return redirect("payments:receipt", reference=reference)
    if request.method == "POST":
        outcome = request.POST.get("outcome")
        if outcome not in ("success", "fail", "cancel"):
            return HttpResponseBadRequest("Unknown outcome")
        payment.gateway_response = {"demo_outcome": outcome}
        payment.save(update_fields=["gateway_response", "updated_at"])
        apply_verification(payment, gateway.verify(payment))
        return redirect("payments:receipt", reference=reference)
    return render(request, "payments/demo_checkout.html", {"payment": payment})


@csrf_exempt
@require_POST
def webhook(request, gateway_code):
    """Server-to-server notification from the provider. We re-check the status before trusting it."""
    try:
        gateway = get_gateway(gateway_code)
    except GatewayError:
        raise Http404
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponseBadRequest("Invalid JSON")

    if isinstance(gateway, PaystackGateway):
        if not gateway.webhook_signature_valid(request.body, request.headers.get("x-paystack-signature")):
            return HttpResponse(status=401)
        reference = (payload.get("data") or {}).get("reference")
    else:  # OPay sends {"payload": {"reference": ...}, "sha512": ..., "type": ...}
        reference = (payload.get("payload") or {}).get("reference") or payload.get("reference")

    payment = Payment.objects.filter(reference=reference, gateway=gateway.code).first() if reference else None
    if payment and payment.status == Payment.Status.PENDING:
        try:
            apply_verification(payment, gateway.verify(payment))
        except GatewayError:
            logger.exception("Webhook verification failed for %s", reference)
            return HttpResponse(status=502)
    return HttpResponse("ok")


# ----------------------------------------------------------- dashboard pages
@business_required
def payment_list(request):
    business = request.user.business
    payments = Payment.objects.filter(business=business)
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status == "attention":
        payments = payments.filter(needs_attention=True)
    elif status in Payment.Status.values:
        payments = payments.filter(status=status)
    if q:
        payments = payments.filter(
            Q(reference__icontains=q) | Q(customer_name__icontains=q) | Q(customer_email__icontains=q)
            | Q(customer_phone__icontains=q) | Q(description__icontains=q)
        )
    summary = Payment.objects.filter(business=business, status=Payment.Status.SUCCESSFUL).aggregate(total=Sum("amount"))
    page = Paginator(payments, 25).get_page(request.GET.get("page"))
    return render(request, "payments/payment_list.html", {
        "page": page, "status": status, "q": q, "statuses": Payment.Status.choices,
        "total_received": summary["total"] or 0,
    })


@business_required
def payment_detail(request, pk):
    payment = get_object_or_404(
        Payment.objects.select_related("product", "service", "transaction"), pk=pk, business=request.user.business
    )
    customer_whatsapp = whatsapp_link(
        payment.customer_phone,
        f"Hello {payment.customer_name}, this is {payment.business.name} about your payment {payment.reference}.",
    )
    return render(request, "payments/payment_detail.html", {"payment": payment, "customer_whatsapp": customer_whatsapp})


@admin_required
@require_POST
def payment_resolve(request, pk):
    payment = get_object_or_404(Payment, pk=pk, business=request.user.business)
    payment.needs_attention = False
    payment.note = (payment.note + " — Marked as resolved.").strip(" —")
    payment.save(update_fields=["needs_attention", "note", "updated_at"])
    messages.success(request, "Payment marked as resolved.")
    return redirect("payment_admin:detail", pk=pk)


@business_required
@require_POST
def payment_recheck(request, pk):
    payment = get_object_or_404(Payment, pk=pk, business=request.user.business)
    if payment.status == Payment.Status.PENDING:
        try:
            payment = apply_verification(payment, get_gateway(payment.gateway).verify(payment))
            messages.info(request, f"Status from provider: {payment.get_status_display()}.")
        except GatewayError as exc:
            messages.error(request, str(exc))
    return redirect("payment_admin:detail", pk=pk)
