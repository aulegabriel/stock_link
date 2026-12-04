"""Connects confirmed payments to inventory (Objective iii)."""
import logging

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from inventory.models import StockTransaction
from inventory.services import record_transaction

from .models import Payment

logger = logging.getLogger("payments")


def apply_verification(payment, result):
    """Save the verified status. On success, record the sale so stock goes down.

    Safe to call many times (return page, webhook, retries): a payment is only
    processed once.
    """
    with transaction.atomic():
        p = Payment.objects.select_for_update().get(pk=payment.pk)
        if p.status == Payment.Status.SUCCESSFUL:
            return p

        p.gateway_response = result.raw or p.gateway_response
        if result.order_no:
            p.gateway_order_no = result.order_no

        if result.status == Payment.Status.SUCCESSFUL:
            if result.amount is not None and result.amount < p.amount:
                p.status = Payment.Status.FAILED
                p.needs_attention = True
                p.note = f"Amount paid ({result.amount}) is less than the amount due ({p.amount})."
                logger.warning("Payment %s underpaid: %s < %s", p.reference, result.amount, p.amount)
            else:
                p.status = Payment.Status.SUCCESSFUL
                p.paid_at = timezone.now()
                if p.item_type == Payment.ItemType.PRODUCT and p.product_id:
                    try:
                        p.transaction = record_transaction(
                            product=p.product,
                            transaction_type=StockTransaction.Type.SALE,
                            quantity=p.quantity,
                            unit_price=p.unit_price,
                            reference=p.reference,
                            note=f"Online payment by {p.customer_name}",
                        )
                    except ValidationError:
                        p.needs_attention = True
                        p.note = (
                            "Payment received but there was not enough stock to record the sale. "
                            "Restock and record it manually, or refund the customer."
                        )
        elif result.status in (Payment.Status.FAILED, Payment.Status.CANCELLED):
            p.status = result.status
        p.save()
    return p
