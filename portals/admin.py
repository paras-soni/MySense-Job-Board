from django import forms
from django.contrib import admin

from .models import MappingOption, Portal, PortalMapping, Status


class PortalMappingForm(forms.ModelForm):
    standard_field = forms.ChoiceField(
        choices=lambda: [("", "---------")] + list(MappingOption.labels().items())
    )

    class Meta:
        model = PortalMapping
        fields = ("source_header", "standard_field")


class PortalMappingInline(admin.TabularInline):
    model = PortalMapping
    form = PortalMappingForm
    extra = 0
    min_num = 0


class PortalAdminForm(forms.ModelForm):
    class Meta:
        model = Portal
        fields = ("name", "is_active")


@admin.register(Portal)
class PortalAdmin(admin.ModelAdmin):
    form = PortalAdminForm
    inlines = [PortalMappingInline]
    list_display = ("name", "is_active", "mapping_count")
    list_filter = ("is_active",)
    search_fields = ("name",)

    @admin.display(description="Mapped columns")
    def mapping_count(self, obj):
        return obj.mappings.count()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        portal = form.instance
        # A portal can't stay active without a Job ID mapping.
        if portal.is_active and not portal.has_job_id_mapping():
            portal.is_active = False
            portal.save(update_fields=["is_active"])
            self.message_user(
                request,
                f"'{portal.name}' was saved as inactive: map a column to Job ID first.",
                level="warning",
            )


@admin.register(Status)
class StatusAdmin(admin.ModelAdmin):
    list_display = ("value", "sort_order")
    list_editable = ("sort_order",)
    ordering = ("sort_order", "value")
