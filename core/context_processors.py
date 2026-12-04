from django.conf import settings


def site(request):
    """Values every template can use."""
    user = getattr(request, "user", None)
    business = getattr(user, "business", None) if user and user.is_authenticated else None
    low_stock_count = 0
    if business is not None:
        from inventory.models import Product

        low_stock_count = Product.objects.for_business(business).low_stock().count()
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_TAGLINE": settings.SITE_TAGLINE,
        "PAYMENT_GATEWAY": settings.PAYMENT_GATEWAY,
        "current_business": business,
        "nav_low_stock_count": low_stock_count,
    }
