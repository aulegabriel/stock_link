from django.urls import path

from . import views

app_name = "businesses"

urlpatterns = [
    path("businesses/", views.directory, name="directory"),
    path("b/<slug:slug>/", views.profile, name="profile"),
]
