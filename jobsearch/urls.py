from django.urls import path

from . import views

urlpatterns = [
    path("search/", views.search, name="search"),
    path("search/export/<str:fmt>/", views.export, name="search_export"),
]
