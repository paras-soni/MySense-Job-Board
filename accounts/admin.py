from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm
from django.contrib.auth.models import Group

from .models import User


class UserCreateForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ("name", "email", "role")

    def clean(self):
        data = super().clean()
        if data.get("password1") != data.get("password2"):
            raise forms.ValidationError("Passwords do not match.")
        return data

    def _post_clean(self):
        super()._post_clean()
        from django.contrib.auth import password_validation

        pw = self.cleaned_data.get("password1")
        if pw:
            try:
                password_validation.validate_password(pw, self.instance)
            except forms.ValidationError as e:
                self.add_error("password1", e)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


admin.site.unregister(Group)  # roles are used instead of groups


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    add_form = UserCreateForm
    change_password_form = AdminPasswordChangeForm
    model = User

    list_display = ("name", "email", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("name", "email")
    ordering = ("name",)

    fieldsets = (
        (None, {"fields": ("name", "email", "role", "is_active")}),
        ("Password", {"description": "Use the 'this form' link on the password field "
                                      "below to reset it.",
                      "fields": ("password",)}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",),
                "fields": ("name", "email", "role", "password1", "password2")}),
    )
    filter_horizontal = ()

    def has_delete_permission(self, request, obj=None):
        # Deactivate instead of deleting, so the activity log keeps its references.
        return False
