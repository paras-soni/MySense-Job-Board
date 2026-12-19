from django.urls import path

from . import views

urlpatterns = [
    path("clients/", views.clients, name="clients"),
    path("clients/rightsourcing/", views.rightsourcing, name="clients_rs"),
]
