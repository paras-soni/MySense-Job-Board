from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "MySense Admin"
admin.site.site_title = "MySense Admin"
admin.site.index_title = "Manage users, portals, statuses, display fields and the activity log"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("manage/", include("console.urls")),
    path("", include("accounts.urls")),
    path("", include("sheets.urls")),
    path("", include("jobsearch.urls")),
]
