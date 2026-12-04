from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = f"{settings.SITE_NAME} administration"
admin.site.site_title = settings.SITE_NAME

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("app/", include("inventory.urls")),
    path("app/business/", include("businesses.dashboard_urls")),
    path("app/payments/", include("payments.dashboard_urls")),
    path("app/reports/", include("reports.urls")),
    path("pay/", include("payments.urls")),
    path("", include("businesses.urls")),
    path("", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
