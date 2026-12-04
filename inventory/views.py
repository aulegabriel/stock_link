import json
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.deletion import RestrictedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required, business_required
from payments.models import Payment

from .forms import CategoryForm, ProductForm, StockTransactionForm
from .models import Category, Product, StockTransaction
from .services import record_transaction


def _stock_value():
    return ExpressionWrapper(F("quantity") * F("price"), output_field=DecimalField(max_digits=16, decimal_places=2))


# ------------------------------------------------------------------ dashboard
@business_required
def dashboard(request):
    business = request.user.business
    products = Product.objects.for_business(business).active()
    today = timezone.localdate()
    month_start = today.replace(day=1)
    txns = StockTransaction.objects.filter(business=business)

    totals = products.aggregate(units=Sum("quantity"), value=Sum(_stock_value()))
    sales_month = txns.filter(transaction_type=StockTransaction.Type.SALE, date__date__gte=month_start).aggregate(
        value=Sum(ExpressionWrapper(F("quantity") * F("unit_price"), output_field=DecimalField(max_digits=16, decimal_places=2)))
    )["value"]
    payments = Payment.objects.filter(business=business)
    online_month = payments.filter(status=Payment.Status.SUCCESSFUL, paid_at__date__gte=month_start).aggregate(
        total=Sum("amount")
    )["total"]

    # Stock in vs stock out for the last 14 days (chart).
    start = today - timedelta(days=13)
    days = [start + timedelta(days=i) for i in range(14)]
    in_by_day = {d: 0 for d in days}
    out_by_day = {d: 0 for d in days}
    for t in txns.filter(date__date__gte=start).only("date", "quantity", "transaction_type"):
        d = timezone.localtime(t.date).date()
        if d in in_by_day:
            (in_by_day if t.is_stock_in else out_by_day)[d] += t.quantity
    chart = {
        "labels": [d.strftime("%d %b") for d in days],
        "stock_in": [in_by_day[d] for d in days],
        "stock_out": [out_by_day[d] for d in days],
    }

    context = {
        "product_count": products.count(),
        "total_units": totals["units"] or 0,
        "stock_value": totals["value"] or 0,
        "low_stock": products.low_stock().select_related("category").order_by("quantity")[:6],
        "low_stock_count": products.low_stock().count(),
        "out_of_stock_count": products.out_of_stock().count(),
        "today_count": txns.filter(date__date=today).count(),
        "sales_month": sales_month or 0,
        "online_month": online_month or 0,
        "recent": txns.select_related("product", "user")[:8],
        "attention_payments": payments.filter(needs_attention=True).count(),
        "pending_payments": payments.filter(status=Payment.Status.PENDING).count(),
        "chart_json": json.dumps(chart),
        "has_products": Product.objects.for_business(business).exists(),
    }
    return render(request, "inventory/dashboard.html", context)


# ------------------------------------------------------------------- products
@business_required
def product_list(request):
    business = request.user.business
    products = Product.objects.for_business(business).select_related("category")
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    status = request.GET.get("status", "")
    sort = request.GET.get("sort", "name")

    if status == "inactive":
        products = products.filter(is_active=False)
    else:
        products = products.active()
        if status == "low":
            products = products.low_stock().exclude(quantity=0)
        elif status == "out":
            products = products.filter(quantity=0)
        elif status == "ok":
            products = products.filter(quantity__gt=F("reorder_level"))
    if q:
        products = products.filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(description__icontains=q))
    if category.isdigit():
        products = products.filter(category_id=category)
    sort_options = {
        "name": "name",
        "qty": "quantity",
        "-qty": "-quantity",
        "price": "price",
        "-price": "-price",
        "updated": "-updated_at",
    }
    products = products.order_by(sort_options.get(sort, "name"))

    page = Paginator(products, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "inventory/product_list.html",
        {
            "page": page,
            "q": q,
            "category": category,
            "status": status,
            "sort": sort,
            "categories": Category.objects.filter(business=business),
        },
    )


@admin_required
def product_create(request):
    business = request.user.business
    form = ProductForm(request.POST or None, request.FILES or None, business=business)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            product = form.save(commit=False)
            product.business = business
            product.quantity = 0
            product.save()
            opening = form.cleaned_data.get("opening_stock") or 0
            if opening > 0:
                record_transaction(
                    product=product,
                    transaction_type=StockTransaction.Type.STOCK_IN,
                    quantity=opening,
                    user=request.user,
                    note="Opening stock",
                )
        messages.success(request, f"'{product.name}' added to inventory.")
        if "add_another" in request.POST:
            return redirect("inventory:product_create")
        return redirect(product)
    return render(request, "inventory/product_form.html", {"form": form, "title": "Add product"})


@admin_required
def product_edit(request, pk):
    business = request.user.business
    product = get_object_or_404(Product, pk=pk, business=business)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product, business=business)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"'{product.name}' updated.")
        return redirect(product)
    return render(request, "inventory/product_form.html", {"form": form, "title": f"Edit {product.name}", "product": product})


@business_required
def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related("category"), pk=pk, business=request.user.business)
    history = product.transactions.select_related("user")
    page = Paginator(history, 15).get_page(request.GET.get("page"))
    totals = history.aggregate(
        received=Sum("quantity", filter=Q(transaction_type__in=StockTransaction.IN_TYPES)),
        issued=Sum("quantity", filter=Q(transaction_type__in=StockTransaction.OUT_TYPES)),
    )
    return render(request, "inventory/product_detail.html", {"product": product, "page": page, "totals": totals})


@admin_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk, business=request.user.business)
    has_history = product.transactions.exists()
    if request.method == "POST":
        if has_history:
            product.is_active = False
            product.show_on_profile = False
            product.save(update_fields=["is_active", "show_on_profile", "updated_at"])
            messages.info(
                request,
                f"'{product.name}' has stock history, so it was deactivated instead of deleted. "
                "Its records are kept for reports.",
            )
        else:
            name = product.name
            product.delete()
            messages.success(request, f"'{name}' deleted.")
        return redirect("inventory:product_list")
    return render(
        request,
        "partials/confirm_delete.html",
        {
            "object": product,
            "kind": "product",
            "cancel_url": "inventory:product_list",
            "warning": (
                "This product has stock transactions. To keep your records accurate it will be "
                "deactivated (hidden) rather than deleted."
            )
            if has_history
            else "",
            "confirm_label": "Deactivate" if has_history else "Delete",
        },
    )


# ----------------------------------------------------------------- categories
@business_required
def category_list(request):
    business = request.user.business
    form = CategoryForm(request.POST or None, business=business)
    if request.method == "POST":
        if not request.user.is_business_admin:
            messages.error(request, "Only an administrator can add categories.")
            return redirect("inventory:category_list")
        if form.is_valid():
            category = form.save(commit=False)
            category.business = business
            category.save()
            messages.success(request, f"Category '{category.name}' added.")
            return redirect("inventory:category_list")
    categories = Category.objects.filter(business=business).annotate(
        product_count=Count("products", filter=Q(products__is_active=True))
    )
    return render(request, "inventory/category_list.html", {"categories": categories, "form": form})


@admin_required
def category_edit(request, pk):
    business = request.user.business
    category = get_object_or_404(Category, pk=pk, business=business)
    form = CategoryForm(request.POST or None, instance=category, business=business)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Category updated.")
        return redirect("inventory:category_list")
    return render(request, "inventory/category_form.html", {"form": form, "category": category})


@admin_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk, business=request.user.business)
    if request.method == "POST":
        try:
            category.delete()
            messages.success(request, f"Category '{category.name}' deleted.")
        except RestrictedError:
            messages.error(
                request, f"'{category.name}' still has products. Move them to another category first."
            )
        return redirect("inventory:category_list")
    return render(
        request,
        "partials/confirm_delete.html",
        {"object": category, "kind": "category", "cancel_url": "inventory:category_list"},
    )


# --------------------------------------------------------------- transactions
@business_required
def transaction_list(request):
    business = request.user.business
    txns = StockTransaction.objects.filter(business=business).select_related("product", "user")
    product = request.GET.get("product", "")
    kind = request.GET.get("type", "")
    direction = request.GET.get("direction", "")
    date_from = request.GET.get("from", "")
    date_to = request.GET.get("to", "")
    q = request.GET.get("q", "").strip()
    if product.isdigit():
        txns = txns.filter(product_id=product)
    if kind in StockTransaction.Type.values:
        txns = txns.filter(transaction_type=kind)
    if direction == "in":
        txns = txns.filter(transaction_type__in=StockTransaction.IN_TYPES)
    elif direction == "out":
        txns = txns.filter(transaction_type__in=StockTransaction.OUT_TYPES)
    if date_from:
        txns = txns.filter(date__date__gte=date_from)
    if date_to:
        txns = txns.filter(date__date__lte=date_to)
    if q:
        txns = txns.filter(Q(product__name__icontains=q) | Q(reference__icontains=q) | Q(note__icontains=q))
    page = Paginator(txns, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "inventory/transaction_list.html",
        {
            "page": page,
            "products": Product.objects.for_business(business).order_by("name"),
            "types": StockTransaction.Type.choices,
            "f": {"product": product, "type": kind, "direction": direction, "from": date_from, "to": date_to, "q": q},
        },
    )


@business_required
def transaction_create(request):
    business = request.user.business
    direction = request.GET.get("direction") or request.POST.get("direction") or ""
    initial = {}
    product_id = request.GET.get("product")
    if product_id and product_id.isdigit():
        initial["product"] = product_id
    if direction == "in":
        initial["transaction_type"] = StockTransaction.Type.STOCK_IN
    elif direction == "out":
        initial["transaction_type"] = StockTransaction.Type.SALE

    form = StockTransactionForm(request.POST or None, business=business, direction=direction, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            txn = record_transaction(
                product=data["product"],
                transaction_type=data["transaction_type"],
                quantity=data["quantity"],
                user=request.user,
                unit_price=data.get("unit_price"),
                reference=data.get("reference", ""),
                note=data.get("note", ""),
                date=data.get("date"),
            )
        except ValidationError as exc:
            form.add_error("quantity", exc.messages[0])
        else:
            product = txn.product
            msg = f"Recorded: {txn.get_transaction_type_display()} of {txn.quantity} × {product.name}. Stock is now {product.quantity}."
            messages.success(request, msg)
            if product.is_low_stock:
                messages.warning(request, f"'{product.name}' is at or below its minimum stock level ({product.reorder_level}).")
            if "add_another" in request.POST:
                url = f"{request.path}?direction={direction}" if direction else request.path
                return redirect(url)
            nxt = request.POST.get("next", "")
            if nxt == "product":
                return redirect(product)
            return redirect("inventory:transaction_list")
    titles = {"in": "Record stock received", "out": "Record sale / stock out"}
    return render(
        request,
        "inventory/transaction_form.html",
        {"form": form, "direction": direction, "title": titles.get(direction, "Record stock movement"),
         "next": request.GET.get("next", "")},
    )
