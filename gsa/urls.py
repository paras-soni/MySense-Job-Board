from django.urls import path

from . import views

urlpatterns = [
    path("gsa/", views.gsa, name="gsa"),
]
