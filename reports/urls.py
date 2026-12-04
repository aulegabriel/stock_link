from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.index, name="index"),
    path("stock/", views.stock_report, name="stock"),
    path("low-stock/", views.low_stock_report, name="low_stock"),
    path("transactions/", views.transaction_report, name="transactions"),
    path("payments/", views.payment_report, name="payments"),
]
