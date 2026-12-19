from django.urls import path

from . import manage, views

urlpatterns = [
    path("clients/", views.clients, name="clients"),
    path("clients/rightsourcing/", views.rightsourcing, name="clients_rs"),
    path("clients/manage/", manage.manage, name="clients_manage"),
    path("clients/manage/state/<str:code>/", manage.manage_state, name="clients_manage_state"),
    path("clients/manage/client/", manage.manage_client, name="clients_manage_client"),
    path("clients/manage/add/", manage.pair_add, name="clients_manage_add"),
    path("clients/manage/pair/<int:pk>/edit/", manage.pair_edit, name="clients_manage_edit"),
    path("clients/manage/pair/<int:pk>/delete/", manage.pair_delete, name="clients_manage_delete"),
    path("clients/manage/remove-client/", manage.client_delete, name="clients_manage_remove"),
]
