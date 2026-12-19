from django.urls import path

from . import views

urlpatterns = [
    path("", views.overview, name="m_overview"),
    path("users/", views.users, name="m_users"),
    path("users/add/", views.user_add, name="m_user_add"),
    path("users/<int:pk>/", views.user_edit, name="m_user_edit"),
    path("users/<int:pk>/delete/", views.user_delete, name="m_user_delete"),
    path("portals/", views.portals, name="m_portals"),
    path("portals/add/", views.portal_edit, name="m_portal_add"),
    path("portals/<int:pk>/", views.portal_edit, name="m_portal_edit"),
    path("portal-mapping/", views.mapping_options, name="m_mapping"),
    path("portal-mapping/reorder/", views.mapping_reorder, name="m_mapping_reorder"),
    path("portal-mapping/<int:pk>/rename/", views.mapping_rename, name="m_mapping_rename"),
    path("portal-mapping/<int:pk>/delete/", views.mapping_delete, name="m_mapping_delete"),
    path("statuses/", views.statuses, name="m_statuses"),
    path("statuses/reorder/", views.status_reorder, name="m_status_reorder"),
    path("statuses/<int:pk>/delete/", views.status_delete, name="m_status_delete"),
    path("default-columns/", views.columns, name="m_columns"),
    path("activity-log/", views.activity_log, name="m_log"),
    path("login-history/", views.login_history, name="m_logins"),
]
