import secrets

from django import forms
from django.db import transaction
from django.db.models import Max

from accounts.admin import UserCreateForm
from accounts.models import User
from jobsearch.models import DisplaySetting
from jobsearch.queries import field_labels
from portals.models import MappingOption, Portal, PortalMapping, Status

RESERVED_LABELS = {"portal"}


def _clean_email(email):
    email = (email or "").strip().lower()
    return email


class UserAddForm(UserCreateForm):
    def clean_email(self):
        email = _clean_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email


class UserEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("name", "email", "role", "is_active")
        labels = {"is_active": "Active"}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        # Admins cannot lock themselves out, so there is always an active admin.
        if self.instance.pk == actor.pk:
            for name in ("role", "is_active"):
                self.fields[name].disabled = True
                self.fields[name].help_text = "You cannot change this on your own account."

    def clean_email(self):
        email = _clean_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email


class PortalForm(forms.ModelForm):
    class Meta:
        model = Portal
        fields = ("name", "is_active")
        labels = {"name": "Portal name", "is_active": "Active"}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Portal.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A portal with this name already exists.")
        return name


def clean_mappings(fields, headers):
    """Validate the ordered mapping rows. Returns (rows, errors)."""
    labels = MappingOption.labels()
    rows, errors = [], []
    seen_fields, seen_headers = set(), set()
    for key, header in zip(fields, headers):
        header = " ".join(header.split())
        label = labels.get(key)
        if label is None:
            errors.append("A mapping option no longer exists. Remove that row and try again.")
            continue
        rows.append({"field": key, "header": header, "label": label})
        if not header:
            errors.append(f"{label}: enter the sheet column heading, or remove the row.")
        elif len(header) > 200:
            errors.append(f"{label}: the heading is longer than 200 characters.")
        elif header.lower() in seen_headers:
            errors.append(f"The heading “{header}” is used twice.")
        if key in seen_fields:
            errors.append(f"{label} is mapped twice.")
        seen_fields.add(key)
        seen_headers.add(header.lower())
    return rows, errors


@transaction.atomic
def save_portal(form, rows):
    """Save portal and mappings in the given order. Returns (portal, was_deactivated)."""
    portal = form.save()
    portal.mappings.all().delete()
    for position, row in enumerate(rows, start=1):
        PortalMapping.objects.create(
            portal=portal, standard_field=row["field"], source_header=row["header"],
            position=position,
        )
    # A portal can't stay active without a Job ID mapping.
    deactivated = portal.is_active and not portal.has_job_id_mapping()
    if deactivated:
        portal.is_active = False
        portal.save(update_fields=["is_active"])
    return portal, deactivated


class MappingOptionForm(forms.Form):
    label = forms.CharField(max_length=50, label="New mapping option")

    def clean_label(self):
        label = " ".join(self.cleaned_data["label"].split())
        taken = {value.casefold() for value in field_labels().values()} | RESERVED_LABELS
        if label.casefold() in taken:
            raise forms.ValidationError("An option with this name already exists.")
        return label

    @transaction.atomic
    def save(self):
        last = MappingOption.objects.aggregate(n=Max("position"))["n"] or 0
        option = MappingOption.objects.create(
            key=f"c_{secrets.token_hex(6)}",  # never reused, so old job values can't resurface
            label=self.cleaned_data["label"],
            position=last + 1,
        )
        setting = DisplaySetting.objects.first()
        if setting:  # show the new column on Search by default
            setting.default_fields = [*setting.default_fields, option.key]
            setting.save()
        return option


class MappingRenameForm(forms.Form):
    label = forms.CharField(max_length=50)

    def __init__(self, *args, option, **kwargs):
        super().__init__(*args, **kwargs)
        self.option = option

    def clean_label(self):
        label = " ".join(self.cleaned_data["label"].split())
        others = {o.label.casefold() for o in MappingOption.objects.exclude(pk=self.option.pk)}
        if label.casefold() in others | RESERVED_LABELS:
            raise forms.ValidationError(f"An option named “{label}” already exists.")
        return label


@transaction.atomic
def delete_option(option):
    """Remove a mapping option from every portal and from the default columns."""
    PortalMapping.objects.filter(standard_field=option.key).delete()
    setting = DisplaySetting.objects.first()
    if setting:
        setting.default_fields = [k for k in setting.default_fields if k != option.key]
        setting.save()
    option.delete()


class StatusForm(forms.ModelForm):
    class Meta:
        model = Status
        fields = ("value",)
        labels = {"value": "Status"}

    def clean_value(self):
        value = " ".join(self.cleaned_data["value"].split())
        if Status.objects.filter(value__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(f"The status “{value}” already exists.")
        return value


class ColumnsForm(forms.Form):
    default_fields = forms.MultipleChoiceField(
        choices=lambda: list(field_labels().items()),
        widget=forms.CheckboxSelectMultiple,
        label="Fields shown by default",
        error_messages={"required": "Choose at least one column."},
    )
