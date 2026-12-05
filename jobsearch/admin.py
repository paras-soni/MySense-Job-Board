from django import forms
from django.contrib import admin

from .models import FIELDS, DisplaySetting


class DisplaySettingForm(forms.ModelForm):
    default_fields = forms.MultipleChoiceField(
        choices=FIELDS,
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Fields shown by default",
        help_text="Users can still change the fields on the Search page.",
    )

    class Meta:
        model = DisplaySetting
        fields = ("default_fields",)

    def clean_default_fields(self):
        chosen = set(self.cleaned_data["default_fields"])
        # Keep the canonical column order.
        return [key for key, _ in FIELDS if key in chosen]


@admin.register(DisplaySetting)
class DisplaySettingAdmin(admin.ModelAdmin):
    form = DisplaySettingForm
    list_display = ("__str__", "fields_summary")

    @admin.display(description="Fields")
    def fields_summary(self, obj):
        labels = dict(FIELDS)
        return ", ".join(labels.get(k, k) for k in obj.default_fields)

    # Single settings row: can be edited, not added twice or deleted.
    def has_add_permission(self, request):
        return not DisplaySetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
