"""Reporting Module (3.6.6): turns stored inventory and transaction data into reports."""
import csv
import json
from datetime import date, timedelta

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.decorators import business_required
from inventory.models import Category, Product, StockTransaction
from payments.models import Payment

MONEY = DecimalField(max_digits=16, decimal_places=2)


def _csv_response(filename, header, rows):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("﻿")  # so Excel opens ₦ and other characters correctly
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


def _date_range(request, default_days=30):
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET.get("from", ""))
    except ValueError:
        start = today - timedelta(days=default_days - 1)
    try:
        end = date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        end = today
    if start > end:
        start, end = end, start
    return start, end


@business_required
def index(request):
    business = request.user.business
    products = Product.objects.for_business(business).active()
    return render(request, "reports/index.html", {
        "product_count": products.count(),
        "low_count": products.low_stock().count(),
        "txn_count": StockTransaction.objects.filter(business=business).count(),
        "payment_count": Payment.objects.filter(business=business, status=Payment.Status.SUCCESSFUL).count(),
    })


@business_required
def stock_report(request):
    """Current stock levels and value of every active product."""
    business = request.user.business
    products = (
        Product.objects.for_business(business).active().select_related("category")
        .annotate(value=ExpressionWrapper(F("quantity") * F("price"), output_field=MONEY))
        .order_by("category__name", "name")
    )
    category = request.GET.get("category", "")
    if category.isdigit():
        products = products.filter(category_id=category)
    totals = products.aggregate(units=Sum("quantity"), total_value=Sum("value"))

    if request.GET.get("export") == "csv":
        rows = [
            [p.name, p.sku, p.category.name if p.category else "", p.get_unit_display(), p.quantity,
             p.reorder_level, p.price, p.value, {"ok": "In stock", "low": "Low", "out": "Out of stock"}[p.stock_status]]
            for p in products
        ]
        return _csv_response(
            f"stock-report-{timezone.localdate()}.csv",
            ["Product", "SKU", "Category", "Unit", "Quantity", "Minimum level", "Selling price", "Stock value", "Status"],
            rows,
        )
    return render(request, "reports/stock.html", {
        "products": products, "totals": totals, "category": category,
        "categories": Category.objects.filter(business=business), "generated": timezone.localtime(),
    })


@business_required
def low_stock_report(request):
    """Products at or below their minimum level, with a suggested reorder quantity."""
    business = request.user.business
    products = list(
        Product.objects.for_business(business).low_stock().select_related("category").order_by("quantity", "name")
    )
    for p in products:
        # Suggest topping up to twice the minimum level.
        p.suggested = max(p.reorder_level * 2 - p.quantity, 1)
        p.suggested_cost = (p.cost_price or p.price) * p.suggested
    if request.GET.get("export") == "csv":
        rows = [[p.name, p.category.name if p.category else "", p.quantity, p.reorder_level, p.suggested,
                 p.suggested_cost] for p in products]
        return _csv_response(
            f"low-stock-{timezone.localdate()}.csv",
            ["Product", "Category", "In stock", "Minimum level", "Suggested reorder", "Estimated cost"],
            rows,
        )
    total_cost = sum((p.suggested_cost for p in products), 0)
    return render(request, "reports/low_stock.html", {
        "products": products, "total_cost": total_cost, "generated": timezone.localtime(),
    })


@business_required
def transaction_report(request):
    """Stock movement history for a date range, with totals by type."""
    business = request.user.business
    start, end = _date_range(request)
    txns = StockTransaction.objects.filter(business=business, date__date__gte=start, date__date__lte=end)
    kind = request.GET.get("type", "")
    product = request.GET.get("product", "")
    if kind in StockTransaction.Type.values:
        txns = txns.filter(transaction_type=kind)
    if product.isdigit():
        txns = txns.filter(product_id=product)
    txns = txns.select_related("product", "user")
    value_expr = ExpressionWrapper(F("quantity") * F("unit_price"), output_field=MONEY)

    if request.GET.get("export") == "csv":
        rows = [
            [timezone.localtime(t.date).strftime("%Y-%m-%d %H:%M"), t.product.name, t.get_transaction_type_display(),
             t.signed_quantity, t.unit_price or "", t.total_value or "", t.balance_after, t.reference, t.note,
             t.user.full_name if t.user else "Online customer"]
            for t in txns
        ]
        return _csv_response(
            f"transactions-{start}-to-{end}.csv",
            ["Date", "Product", "Type", "Quantity", "Unit price", "Value", "Balance after", "Reference", "Note", "Recorded by"],
            rows,
        )

    by_type = []
    labels = dict(StockTransaction.Type.choices)
    for row in txns.values("transaction_type").annotate(count=Count("id"), qty=Sum("quantity"), value=Sum(value_expr)).order_by("transaction_type"):
        row["label"] = labels.get(row["transaction_type"], row["transaction_type"])
        row["is_in"] = row["transaction_type"] in StockTransaction.IN_TYPES
        by_type.append(row)
    totals = txns.aggregate(
        qty_in=Sum("quantity", filter=Q(transaction_type__in=StockTransaction.IN_TYPES)),
        qty_out=Sum("quantity", filter=Q(transaction_type__in=StockTransaction.OUT_TYPES)),
        sales=Sum(value_expr, filter=Q(transaction_type=StockTransaction.Type.SALE)),
    )
    top_sellers = (
        txns.filter(transaction_type=StockTransaction.Type.SALE)
        .values("product__name").annotate(qty=Sum("quantity"), value=Sum(value_expr)).order_by("-qty")[:5]
    )
    return render(request, "reports/transactions.html", {
        "txns": txns[:500], "txn_total": txns.count(), "by_type": by_type, "totals": totals,
        "top_sellers": top_sellers, "start": start, "end": end, "kind": kind, "product": product,
        "types": StockTransaction.Type.choices,
        "products": Product.objects.for_business(business).order_by("name"),
        "generated": timezone.localtime(),
    })


@business_required
def payment_report(request):
    """Online payments received in a date range."""
    business = request.user.business
    start, end = _date_range(request)
    payments = Payment.objects.filter(business=business, created_at__date__gte=start, created_at__date__lte=end)
    if request.GET.get("export") == "csv":
        rows = [
            [timezone.localtime(p.created_at).strftime("%Y-%m-%d %H:%M"), p.reference, p.description, p.quantity,
             p.amount, p.get_status_display(), p.customer_name, p.customer_phone, p.gateway]
            for p in payments
        ]
        return _csv_response(
            f"payments-{start}-to-{end}.csv",
            ["Date", "Reference", "Item", "Qty", "Amount", "Status", "Customer", "Phone", "Gateway"],
            rows,
        )
    by_status = {row["status"]: row for row in payments.values("status").annotate(count=Count("id"), total=Sum("amount"))}
    status_rows = [
        {"code": code, "label": label, "count": by_status.get(code, {}).get("count", 0),
         "total": by_status.get(code, {}).get("total") or 0}
        for code, label in Payment.Status.choices
    ]
    successful = payments.filter(status=Payment.Status.SUCCESSFUL)
    daily = {}
    for p in successful.only("paid_at", "created_at", "amount"):
        d = timezone.localtime(p.paid_at or p.created_at).date()
        daily[d] = daily.get(d, 0) + float(p.amount)
    span = (end - start).days + 1
    days = [start + timedelta(days=i) for i in range(min(span, 92))]
    chart = {"labels": [d.strftime("%d %b") for d in days], "values": [daily.get(d, 0) for d in days]}
    return render(request, "reports/payments.html", {
        "payments": payments[:500], "status_rows": status_rows, "start": start, "end": end,
        "received": successful.aggregate(t=Sum("amount"))["t"] or 0,
        "products_total": successful.filter(item_type=Payment.ItemType.PRODUCT).aggregate(t=Sum("amount"))["t"] or 0,
        "services_total": successful.filter(item_type=Payment.ItemType.SERVICE).aggregate(t=Sum("amount"))["t"] or 0,
        "chart_json": json.dumps(chart), "generated": timezone.localtime(),
    })