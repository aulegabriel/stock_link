from django.urls import path

from . import views

app_name = "payment_admin"

urlpatterns = [
    path("", views.payment_list, name="list"),
    path("<int:pk>/", views.payment_detail, name="detail"),
    path("<int:pk>/resolve/", views.payment_resolve, name="resolve"),
    path("<int:pk>/recheck/", views.payment_recheck, name="recheck"),
]
