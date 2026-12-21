from django.conf import settings
from django.contrib import admin
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseRedirect
from django.urls import include, path, reverse

admin.site.site_header = "MySense Admin"
admin.site.site_title = "MySense Admin"
admin.site.index_title = "Manage users, portals, statuses, display fields and the activity log"



def _admin_login(request, extra_context=None):
    # No second password form: /admin/ uses the app's login, with its lockout.
    if request.user.is_authenticated and request.user.is_staff:
        return HttpResponseRedirect(reverse("admin:index"))
    return redirect_to_login(request.GET.get("next") or reverse("admin:index"))


admin.site.login = _admin_login

urlpatterns = [
    path("manage/", include("console.urls")),
    path("", include("accounts.urls")),
    path("", include("sheets.urls")),
    path("", include("jobsearch.urls")),
    path("", include("clients.urls")),
    path("", include("gsa.urls")),
]

if settings.ENABLE_DJANGO_ADMIN:
    urlpatterns.insert(0, path("admin/", admin.site.urls))
