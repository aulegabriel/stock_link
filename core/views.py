from django.db.models import Count, Q
from django.shortcuts import render

from businesses.models import Business


def home(request):
    featured = (
        Business.objects.filter(is_published=True)
        .annotate(
            product_count=Count("products", filter=Q(products__is_active=True, products__show_on_profile=True), distinct=True),
            service_count=Count("services", filter=Q(services__is_active=True), distinct=True),
        )
        .order_by("-updated_at")[:6]
    )
    service_categories = [
        ("plumbing", "Plumbers", "bi-droplet"),
        ("electrical", "Electricians", "bi-lightning-charge"),
        ("ac_repair", "AC technicians", "bi-snow"),
        ("tailoring", "Tailors", "bi-scissors"),
        ("building", "Builders", "bi-bricks"),
        ("carpentry", "Carpenters", "bi-hammer"),
        ("welding", "Welders", "bi-fire"),
        ("mechanic", "Mechanics", "bi-car-front"),
        ("retail", "Shops", "bi-shop"),
    ]
    return render(request, "core/home.html", {"featured": featured, "service_categories": service_categories})

