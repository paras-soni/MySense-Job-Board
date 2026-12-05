from django.contrib import admin

from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    """Read-only audit trail: who did what, and when."""

    list_display = ("created_at", "user", "action", "portal_name", "details")
    list_filter = ("action", "user", "portal_name")
    search_fields = ("portal_name", "details", "user__name", "user__email")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
