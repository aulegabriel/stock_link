from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("me/", views.account, name="account"),
    path("users/", views.staff_list, name="staff_list"),
    path("users/add/", views.staff_create, name="staff_create"),
    path("users/<int:pk>/edit/", views.staff_edit, name="staff_edit"),
]
