from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import admin_required, business_required
from inventory.models import Product

from .forms import BusinessProfileForm, ServiceForm
from .models import Business, Service


# ---------------------------------------------------------------- public pages
def directory(request):
    """Customers browse SMEs and service providers (Use case: View Business Profile)."""
    businesses = Business.objects.filter(is_published=True)
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    kind = request.GET.get("type", "")
    if q:
        businesses = businesses.filter(
            Q(name__icontains=q)
            | Q(description__icontains=q)
            | Q(city__icontains=q)
            | Q(state__icontains=q)
            | Q(services__name__icontains=q)
        ).distinct()
    if category in Business.Category.values:
        businesses = businesses.filter(category=category)
    if kind == "services":
        businesses = businesses.filter(business_type__in=["services", "both"])
    elif kind == "products":
        businesses = businesses.filter(business_type__in=["products", "both"])
    businesses = businesses.annotate(
        product_count=Count("products", filter=Q(products__is_active=True, products__show_on_profile=True), distinct=True),
        service_count=Count("services", filter=Q(services__is_active=True), distinct=True),
    ).order_by("name")
    page = Paginator(businesses, 12).get_page(request.GET.get("page"))
    return render(
        request,
        "businesses/directory.html",
        {"page": page, "q": q, "category": category, "kind": kind, "categories": Business.Category.choices},
    )


def profile(request, slug):
    business = get_object_or_404(Business, slug=slug)
    is_member = request.user.is_authenticated and request.user.business_id == business.pk
    if not business.is_published and not is_member:
        return render(request, "businesses/unavailable.html", {"business": business}, status=404)
    products = Product.objects.public().filter(business=business).select_related("category")
    q = request.GET.get("q", "").strip()
    if q:
        products = products.filter(Q(name__icontains=q) | Q(category__name__icontains=q))
    services = business.services.filter(is_active=True)
    return render(
        request,
        "businesses/profile.html",
        {"business": business, "products": products, "services": services, "q": q, "is_member": is_member},
    )


# ------------------------------------------------------------- dashboard pages
@admin_required
def edit_profile(request):
    business = request.user.business
    form = BusinessProfileForm(request.POST or None, request.FILES or None, instance=business)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Business profile saved.")
        return redirect("business_admin:edit_profile")
    return render(request, "businesses/profile_form.html", {"form": form, "business": business})


@business_required
def service_list(request):
    services = request.user.business.services.all()
    return render(request, "businesses/service_list.html", {"services": services})


@admin_required
def service_form(request, pk=None):
    service = get_object_or_404(Service, pk=pk, business=request.user.business) if pk else None
    form = ServiceForm(request.POST or None, instance=service)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.business = request.user.business
        obj.save()
        messages.success(request, f"Service '{obj.name}' saved.")
        return redirect("business_admin:service_list")
    return render(request, "businesses/service_form.html", {"form": form, "service": service})


@admin_required
def service_delete(request, pk):
    service = get_object_or_404(Service, pk=pk, business=request.user.business)
    if request.method == "POST":
        name = service.name
        service.delete()
        messages.success(request, f"Service '{name}' deleted.")
        return redirect("business_admin:service_list")
    return render(
        request,
        "partials/confirm_delete.html",
        {"object": service, "kind": "service", "cancel_url": "business_admin:service_list"},
    )
