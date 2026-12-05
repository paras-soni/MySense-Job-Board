from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Job Sheets Admin"
admin.site.site_title = "Job Sheets Admin"
admin.site.index_title = "Manage users, portals, statuses, display fields and the activity log"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("sheets.urls")),
    path("", include("jobsearch.urls")),
]
