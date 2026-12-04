"""Business rules for changing stock.

All stock changes go through `record_transaction`, so the product quantity and
the transaction history can never disagree (Data Integrity requirement).
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Product, StockTransaction


def record_transaction(
    *,
    product,
    transaction_type,
    quantity,
    user=None,
    unit_price=None,
    reference="",
    note="",
    date=None,
):
    """Record a stock movement and update the product quantity in one database transaction.

    Raises ValidationError if the quantity is invalid or there isn't enough stock.
    """
    if transaction_type not in StockTransaction.Type.values:
        raise ValidationError("Unknown transaction type.")
    if quantity is None or int(quantity) <= 0:
        raise ValidationError("Quantity must be at least 1.")
    quantity = int(quantity)
    is_in = transaction_type in StockTransaction.IN_TYPES

    with transaction.atomic():
        # Lock the row so two people can't sell the last item at the same time.
        locked = Product.objects.select_for_update().get(pk=product.pk)
        if is_in:
            locked.quantity += quantity
        else:
            if quantity > locked.quantity:
                raise ValidationError(
                    f"Not enough stock: only {locked.quantity} {locked.get_unit_display().lower()}(s) "
                    f"of '{locked.name}' available."
                )
            locked.quantity -= quantity
        locked.save(update_fields=["quantity", "updated_at"])

        if unit_price is None:
            if transaction_type in (StockTransaction.Type.SALE, StockTransaction.Type.RETURN):
                unit_price = locked.price
            elif transaction_type == StockTransaction.Type.STOCK_IN:
                unit_price = locked.cost_price

        txn = StockTransaction.objects.create(
            business_id=locked.business_id,
            product=locked,
            user=user,
            transaction_type=transaction_type,
            quantity=quantity,
            unit_price=unit_price,
            balance_after=locked.quantity,
            reference=reference or "",
            note=note or "",
            date=date or timezone.now(),
        )

    product.quantity = locked.quantity  # keep the caller's object up to date
    return txn
