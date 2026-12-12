from django.urls import path

from . import views

urlpatterns = [
    path("", views.overview, name="m_overview"),
    path("users/", views.users, name="m_users"),
    path("users/add/", views.user_add, name="m_user_add"),
    path("users/<int:pk>/", views.user_edit, name="m_user_edit"),
    path("portals/", views.portals, name="m_portals"),
    path("portals/add/", views.portal_edit, name="m_portal_add"),
    path("portals/<int:pk>/", views.portal_edit, name="m_portal_edit"),
    path("portal-mapping/", views.mapping_options, name="m_mapping"),
    path("portal-mapping/<int:pk>/move/<str:direction>/", views.mapping_move, name="m_mapping_move"),
    path("portal-mapping/<int:pk>/delete/", views.mapping_delete, name="m_mapping_delete"),
    path("statuses/", views.statuses, name="m_statuses"),
    path("statuses/<int:pk>/move/<str:direction>/", views.status_move, name="m_status_move"),
    path("statuses/<int:pk>/delete/", views.status_delete, name="m_status_delete"),
    path("default-columns/", views.columns, name="m_columns"),
    path("activity-log/", views.activity_log, name="m_log"),
    path("login-history/", views.login_history, name="m_logins"),
]
