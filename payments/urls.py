from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("product/<int:pk>/", views.checkout_product, name="checkout_product"),
    path("service/<int:pk>/", views.checkout_service, name="checkout_service"),
    path("return/<str:reference>/", views.payment_return, name="return"),
    path("receipt/<str:reference>/", views.receipt, name="receipt"),
    path("test-checkout/<str:reference>/", views.demo_checkout, name="demo_checkout"),
    path("webhook/<str:gateway_code>/", views.webhook, name="webhook"),
]
