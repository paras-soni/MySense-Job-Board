from django.urls import path

from . import views

urlpatterns = [
    path("", views.sheets_home, name="home"),
    path("sheets/<int:portal_id>/upload/", views.upload, name="upload"),
    path("sheets/preview/<int:pk>/", views.preview, name="upload_preview"),
    path("sheets/preview/<int:pk>/confirm/", views.confirm, name="upload_confirm"),
    path("sheets/preview/<int:pk>/cancel/", views.cancel, name="upload_cancel"),
    path("sheets/<int:portal_id>/delete/", views.delete_sheet, name="sheet_delete"),
    path("sheets/delete-all/", views.delete_all, name="sheets_delete_all"),
]
