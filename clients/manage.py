"""Clients > Manage: admins add, rename, move and remove clients and states."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from jobsearch.states import BY_ABBR, STATES

from .models import ClientAlias, ClientState, Roster, norm

NAME_MAX = ClientState._meta.get_field("client").max_length


def admin_only(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_admin:
            raise PermissionDenied
        request.section = "clients_manage"  # lights up the sidebar entry
        return view(request, *args, **kwargs)
    return wrapper


def roster_of(value):
    return value if value in Roster.values else Roster.MAIN


def label(code):
    return f"{code} - {BY_ABBR[code]}"


def index_url(roster, by):
    return f"{reverse('clients_manage')}?{urlencode({'list': roster, 'by': by})}"


def state_url(roster, code):
    return f"{reverse('clients_manage_state', args=[code])}?{urlencode({'list': roster})}"


def client_url(roster, name):
    return f"{reverse('clients_manage_client')}?{urlencode({'list': roster, 'name': name})}"


def back(request, fallback):
    """Where to return to after a change: the page it came from, if that is on this site."""
    target = request.POST.get("next") or request.GET.get("back") or ""
    ok = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                         require_https=request.is_secure())
    return redirect(target if ok and target.startswith("/clients/manage/") else fallback)


def clean_name(text):
    return " ".join((text or "").split())


def existing_spelling(roster, name):
    """The spelling already in use for this client in this list, if any."""
    row = ClientState.objects.filter(roster=roster, key=norm(name)).first()
    return row.client if row else name


def drop_orphan_aliases(roster, name):
    if roster == Roster.MAIN and not ClientState.objects.filter(roster=roster, key=norm(name)).exists():
        ClientAlias.objects.filter(client=name).delete()


# Pages ------------------------------------------------------------------

@admin_only
def manage(request):
    roster = roster_of(request.GET.get("list"))
    by = "client" if request.GET.get("by") == "client" else "state"
    pairs = ClientState.objects.filter(roster=roster)
    if by == "state":
        counts = dict(pairs.values_list("state").annotate(n=Count("id")))
        entries = [{"label": label(a), "count": counts.get(a, 0), "url": state_url(roster, a)}
                   for a, _ in STATES]
    else:
        names = {}
        for client, in pairs.values_list("client"):
            names[client] = names.get(client, 0) + 1
        entries = [{"label": n, "count": c, "url": client_url(roster, n)}
                   for n, c in sorted(names.items(), key=lambda kv: kv[0].casefold())]
    return render(request, "clients/manage.html", {
        "roster": roster, "by": by, "entries": entries, "rosters": Roster.choices,
        "state_options": [{"abbr": a, "name": n} for a, n in STATES],
        "roster_name": Roster(roster).label,
        "next": index_url(roster, by),
    })


@admin_only
def manage_state(request, code):
    code = code.upper()
    if code not in BY_ABBR:
        raise Http404
    roster = roster_of(request.GET.get("list"))
    rows = sorted(ClientState.objects.filter(roster=roster, state=code),
                  key=lambda r: r.client.casefold())
    here = state_url(roster, code)
    return render(request, "clients/manage_state.html", {
        "roster": roster, "roster_name": Roster(roster).label, "code": code,
        "state_label": label(code), "rows": rows, "here": here,
        "back_url": index_url(roster, "state"), "back_q": urlencode({"back": here}),
        "client_names": sorted({c for c, in ClientState.objects.filter(roster=roster)
                                .values_list("client")}, key=str.casefold),
    })


@admin_only
def manage_client(request):
    roster = roster_of(request.GET.get("list"))
    name = clean_name(request.GET.get("name"))
    rows = sorted(ClientState.objects.filter(roster=roster, key=norm(name)), key=lambda r: r.state)
    if not rows:
        raise Http404
    name = rows[0].client
    used = {r.state for r in rows}
    here = client_url(roster, name)
    return render(request, "clients/manage_client.html", {
        "roster": roster, "roster_name": Roster(roster).label, "name": name,
        "rows": [{"obj": r, "label": label(r.state),
                  "options": [{"abbr": a, "name": n} for a, n in STATES if a == r.state or a not in used]}
                 for r in rows],
        "free_states": [{"abbr": a, "name": n} for a, n in STATES if a not in used],
        "here": here, "back_url": index_url(roster, "client"),
        "back_q": urlencode({"back": here}),
        "remove_q": urlencode({"list": roster, "name": name, "back": index_url(roster, "client")}),
    })


# Changes (POST only) ----------------------------------------------------

@admin_only
@require_POST
def pair_add(request):
    roster = roster_of(request.POST.get("list"))
    code = (request.POST.get("state") or "").upper()
    name = clean_name(request.POST.get("client"))
    fallback = index_url(roster, "client")
    if code not in BY_ABBR:
        messages.error(request, "Choose a state.")
    elif not name:
        messages.error(request, "Enter a client name.")
    elif len(name) > NAME_MAX:
        messages.error(request, f"Client names can be at most {NAME_MAX} characters.")
    else:
        name = existing_spelling(roster, name)
        _, created = ClientState.objects.get_or_create(
            roster=roster, state=code, key=norm(name), defaults={"client": name})
        if created:
            messages.success(request, f"Added {name} to {label(code)}.")
        else:
            messages.warning(request, f"{name} is already listed under {label(code)}.")
        fallback = client_url(roster, name) if request.POST.get("open") == "client" \
            else state_url(roster, code)
    return back(request, fallback)


@admin_only
@require_POST
@transaction.atomic
def pair_edit(request, pk):
    """Send `state` to move this client to another state; send `client` to rename the client
    (in every state of this list)."""
    row = ClientState.objects.select_for_update().filter(pk=pk).first()
    if row is None:
        raise Http404
    roster = row.roster
    fallback = state_url(roster, row.state)
    if "state" in request.POST:
        code = request.POST["state"].upper()
        fallback = client_url(roster, row.client)
        if code not in BY_ABBR:
            messages.error(request, "Choose a state.")
        elif code == row.state:
            pass
        elif ClientState.objects.filter(roster=roster, state=code, key=row.key).exists():
            messages.error(request, f"{row.client} is already listed under {label(code)}.")
        else:
            old = row.state
            row.state = code
            row.save()
            messages.success(request, f"Moved {row.client} from {label(old)} to {label(code)}.")
    else:
        new = clean_name(request.POST.get("client"))
        if not new:
            messages.error(request, "Enter a client name.")
        elif len(new) > NAME_MAX:
            messages.error(request, f"Client names can be at most {NAME_MAX} characters.")
        elif new == row.client:
            pass
        elif norm(new) != row.key and ClientState.objects.filter(roster=roster, key=norm(new)).exists():
            messages.error(request, f"A client called {existing_spelling(roster, new)} already exists.")
        else:
            old = row.client
            count = rename_client(roster, old, new)
            messages.success(request, f"Renamed {old} to {new}" + (f" in {count} states." if count > 1 else "."))
            if request.POST.get("open") == "client":
                fallback = client_url(roster, new)
    return back(request, fallback)


def rename_client(roster, old, new):
    rows = ClientState.objects.filter(roster=roster, key=norm(old))
    count = 0
    for r in rows:
        r.client = new
        r.save()
        count += 1
    if roster == Roster.MAIN:
        ClientAlias.objects.filter(client=old).update(client=new)
    return count


@admin_only
@require_POST
@transaction.atomic
def pair_delete(request, pk):
    row = ClientState.objects.filter(pk=pk).first()
    if row is None:
        raise Http404
    roster, name, code = row.roster, row.client, row.state
    row.delete()
    drop_orphan_aliases(roster, name)
    messages.success(request, f"Removed {name} from {label(code)}.")
    came_from = request.POST.get("next") or request.GET.get("back") or ""
    if came_from.startswith(reverse("clients_manage_client")) \
            and not ClientState.objects.filter(roster=roster, key=norm(name)).exists():
        return redirect(index_url(roster, "client"))  # that client's page is gone
    return back(request, state_url(roster, code))


@admin_only
@require_POST
@transaction.atomic
def client_delete(request):
    """Remove a client from every state of the list."""
    roster = roster_of(request.GET.get("list"))  # the confirm pop-up posts to a URL that carries these
    name = clean_name(request.GET.get("name"))
    rows = ClientState.objects.filter(roster=roster, key=norm(name))
    shown = rows.first().client if rows.exists() else name
    count = rows.delete()[0]
    drop_orphan_aliases(roster, shown)
    if count:
        messages.success(request, f"Removed {shown} from {count} state{'s' if count != 1 else ''}.")
    return back(request, index_url(roster, "client"))
