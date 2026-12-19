from collections import defaultdict
from functools import wraps

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from accounts import security
from accounts.models import LoginEvent, LoginOutcome, Role, User
from jobsearch.models import DisplaySetting
from jobsearch.queries import default_fields
from portals.models import MappingOption, Portal, PortalMapping, StandardField, Status
from sheets.models import Action, ActivityLog, Sheet
from . import forms

LOG_PAGE_SIZE = 50


def admin_page(section):
    """Admins only; `section` drives the sidebar highlight."""
    def decorate(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if not request.user.is_admin:
                raise PermissionDenied
            request.section = section
            return view(request, *args, **kwargs)
        return wrapper
    return decorate


@admin_page("overview")
def overview(request):
    return render(request, "console/overview.html", {
        "stats": [
            ("Active users", User.objects.filter(is_active=True).count()),
            ("Active portals", Portal.objects.filter(is_active=True).count()),
            ("Current sheets", Sheet.objects.count()),
            ("Total jobs", Sheet.objects.aggregate(n=Sum("job_count"))["n"] or 0),
        ],
        "entries": ActivityLog.objects.select_related("user")[:10],
    })


# Users ------------------------------------------------------------------

@admin_page("users")
def users(request):
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    state = request.GET.get("state", "")
    qs = User.objects.all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q))
    if role in Role.values:
        qs = qs.filter(role=role)
    if state in ("active", "inactive"):
        qs = qs.filter(is_active=state == "active")
    return render(request, "console/users.html", {
        "users": qs, "q": q, "role": role, "state": state, "roles": Role.choices,
    })


@admin_page("users")
def user_add(request):
    form = forms.UserAddForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"Added {user.name}.")
        return redirect("m_users")
    return render(request, "console/user_form.html", {"form": form, "target": None})


@admin_page("users")
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    action = request.POST.get("action")
    # Separate model instances: a failed edit must not change what the page shows.
    form = forms.UserEditForm(
        request.POST if action == "save" else None,
        instance=User.objects.get(pk=pk), actor=request.user,
    )
    password_form = SetPasswordForm(target, request.POST if action == "password" else None)
    if action == "save" and form.is_valid():
        user = form.save()
        messages.success(request, f"Saved {user.name}.")
        return redirect("m_users")
    if action == "password" and password_form.is_valid():
        password_form.save()
        security.unlock(target.email)  # a new password also lifts a lockout
        if target.pk == request.user.pk:
            update_session_auth_hash(request, target)  # stay logged in
        messages.success(request, f"Password reset for {target.name}.")
        return redirect("m_users")
    return render(request, "console/user_form.html", {
        "form": form, "password_form": password_form, "target": target,
    })


@admin_page("users")
@require_POST
def user_delete(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk:
        messages.error(request, "You cannot delete your own account.")
        return redirect("m_users")
    name = target.name
    target.delete()  # uploads and activity keep the name (their user link is set to empty)
    messages.success(request, f"Deleted {name}.")
    return redirect("m_users")


# Portals ----------------------------------------------------------------

@admin_page("portals")
def portals(request):
    rows = Portal.objects.annotate(mapped=Count("mappings", distinct=True),
                                   jobs_count=Max("sheet__job_count"))
    return render(request, "console/portals.html", {"portals": rows})


@admin_page("portals")
def portal_edit(request, pk=None):
    portal = get_object_or_404(Portal, pk=pk) if pk else None
    errors = []
    if request.method == "POST":
        instance = Portal.objects.get(pk=pk) if pk else None
        form = forms.PortalForm(request.POST, instance=instance)
        rows, errors = forms.clean_mappings(
            request.POST.getlist("map_field"), request.POST.getlist("map_header")
        )
        if form.is_valid() and not errors:
            saved, deactivated = forms.save_portal(form, rows)
            if deactivated:
                messages.warning(
                    request,
                    f"'{saved.name}' was saved as inactive: map a column to Job ID first.",
                )
            else:
                messages.success(request, f"Saved {saved.name}.")
            return redirect("m_portals")
    else:
        form = forms.PortalForm(instance=portal, initial=None if portal else {"is_active": True})
        labels = MappingOption.labels()
        rows = [
            {"field": m.standard_field, "header": m.source_header,
             "label": labels.get(m.standard_field, m.standard_field)}
            for m in (portal.mappings.all() if portal else [])
        ]
    return render(request, "console/portal_form.html", {
        "portal": portal, "form": form, "rows": rows, "errors": errors,
        "options": [{"key": k, "label": v} for k, v in MappingOption.labels().items()],
    })


# Ordered lists (mapping options and statuses) ---------------------------

@transaction.atomic
def _reorder(model, attr, pks):
    """Save a dragged order. `pks` must be exactly the items that exist now."""
    items = {item.pk: item for item in model.objects.all()}
    if len(pks) != len(items) or set(pks) != set(items):
        return False  # the list changed in another tab; the page reloads
    for position, pk in enumerate(pks, start=1):
        setattr(items[pk], attr, position)
    model.objects.bulk_update(items.values(), [attr])
    return True


def _reorder_response(request, model, attr):
    pks = [int(x) for x in request.POST.getlist("order") if x.isdigit()]
    return HttpResponse(status=204 if _reorder(model, attr, pks) else 409)


@admin_page("mapping")
def mapping_options(request):
    form = forms.MappingOptionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        option = form.save()
        messages.success(request, f"Added the mapping option {option.label}.")
        return redirect("m_mapping")
    used = defaultdict(list)
    for key, name in (PortalMapping.objects.order_by("portal__name")
                      .values_list("standard_field", "portal__name")):
        used[key].append(name)
    options = [{"obj": o, "portals": used.get(o.key, [])} for o in MappingOption.objects.all()]
    return render(request, "console/mapping_options.html", {"form": form, "options": options})


@require_POST
@admin_page("mapping")
def mapping_reorder(request):
    return _reorder_response(request, MappingOption, "position")


@require_POST
@admin_page("mapping")
def mapping_rename(request, pk):
    option = get_object_or_404(MappingOption, pk=pk)
    form = forms.MappingRenameForm(request.POST, option=option)
    if form.is_valid():
        option.label = form.cleaned_data["label"]
        option.save(update_fields=["label"])
        messages.success(request, f"Renamed to {option.label}.")
    else:
        messages.error(request, " ".join(form.errors.get("label", [])))
    return redirect("m_mapping")


@require_POST
@admin_page("mapping")
def mapping_delete(request, pk):
    option = get_object_or_404(MappingOption, pk=pk)
    if option.key == StandardField.JOB_ID:  # every portal needs it
        raise Http404
    label = option.label
    forms.delete_option(option)
    messages.success(request, f"Deleted the mapping option {label}.")
    return redirect("m_mapping")


@admin_page("statuses")
def statuses(request):
    add_form = forms.StatusForm()
    if request.method == "POST":
        pk = request.POST.get("pk", "")
        instance = get_object_or_404(Status, pk=int(pk)) if pk.isdigit() else None
        form = forms.StatusForm(request.POST, instance=instance)
        if form.is_valid():
            status = form.save(commit=False)
            if instance is None:
                status.sort_order = (Status.objects.aggregate(n=Max("sort_order"))["n"] or 0) + 1
            status.save()
            messages.success(request, f"Saved the status {status.value}.")
            return redirect("m_statuses")
        if instance is None:
            add_form = form
        else:
            messages.error(request, " ".join(form.errors.get("value", [])))
            return redirect("m_statuses")
    return render(request, "console/statuses.html", {
        "form": add_form, "statuses": Status.objects.all(),
    })


@require_POST
@admin_page("statuses")
def status_reorder(request):
    return _reorder_response(request, Status, "sort_order")


@require_POST
@admin_page("statuses")
def status_delete(request, pk):
    status = get_object_or_404(Status, pk=pk)
    value = status.value
    status.delete()
    messages.success(request, f"Deleted the status {value}.")
    return redirect("m_statuses")


# System -----------------------------------------------------------------

@admin_page("columns")
def columns(request):
    if request.method == "POST":
        form = forms.ColumnsForm(request.POST)
        if form.is_valid():
            chosen = set(form.cleaned_data["default_fields"])
            setting = DisplaySetting.objects.first() or DisplaySetting()
            setting.default_fields = [k for k, _ in form.fields["default_fields"].choices if k in chosen]
            setting.save()
            messages.success(request, "Saved the default columns.")
            return redirect("m_columns")
    else:
        form = forms.ColumnsForm(initial={"default_fields": default_fields()})
    return render(request, "console/columns.html", {"form": form})


def _date(value):
    try:
        return parse_date(value or "")
    except ValueError:  # well formed but impossible, e.g. 2026-02-30
        return None


@admin_page("log")
def activity_log(request):
    f = {k: request.GET.get(k, "").strip() for k in ("user", "action", "portal", "start", "end")}
    qs = ActivityLog.objects.select_related("user")
    if f["user"].isdigit():
        qs = qs.filter(user_id=int(f["user"]))
    if f["action"] in Action.values:
        qs = qs.filter(action=f["action"])
    if f["portal"]:
        qs = qs.filter(portal_name=f["portal"])
    if _date(f["start"]):
        qs = qs.filter(created_at__date__gte=_date(f["start"]))
    if _date(f["end"]):
        qs = qs.filter(created_at__date__lte=_date(f["end"]))
    page = Paginator(qs, LOG_PAGE_SIZE).get_page(request.GET.get("page"))
    names = ActivityLog.objects.exclude(portal_name="").order_by("portal_name")
    return render(request, "console/log.html", {
        "page": page, "entries": page, "f": f,
        "query": urlencode({k: v for k, v in f.items() if v}),
        "users": User.objects.all(), "actions": Action.choices,
        "portal_names": names.values_list("portal_name", flat=True).distinct(),
    })


@admin_page("logins")
def login_history(request):
    f = {k: request.GET.get(k, "").strip() for k in ("email", "outcome")}
    qs = LoginEvent.objects.all()
    if f["email"]:
        qs = qs.filter(email__icontains=f["email"])
    if f["outcome"] in LoginOutcome.values:
        qs = qs.filter(outcome=f["outcome"])
    return render(request, "console/logins.html", {
        "page": Paginator(qs, LOG_PAGE_SIZE).get_page(request.GET.get("page")),
        "f": f, "outcomes": LoginOutcome.choices,
        "query": urlencode({k: v for k, v in f.items() if v}),
        "online": User.online(),
    })
