from django.urls import path

from . import views

app_name = "business_admin"

urlpatterns = [
    path("", views.edit_profile, name="edit_profile"),
    path("services/", views.service_list, name="service_list"),
    path("services/add/", views.service_form, name="service_create"),
    path("services/<int:pk>/edit/", views.service_form, name="service_edit"),
    path("services/<int:pk>/delete/", views.service_delete, name="service_delete"),
]
