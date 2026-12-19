from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from jobsearch.states import BY_ABBR, STATES, spellings

from .models import ClientAlias, ClientState, norm


def load():
    """The two lists as [state code, client] pairs, plus other spellings of main-list clients.
    Read fresh on every request so changes made under Manage show up at once."""
    data = {"main": [], "rs": [], "aliases": {}}
    for roster, code, client in ClientState.objects.values_list("roster", "state", "client"):
        data[roster].append([code, client])
    for roster in ("main", "rs"):
        data[roster].sort(key=lambda p: (p[0], p[1].casefold()))
    for client, alias in ClientAlias.objects.values_list("client", "alias"):
        data["aliases"].setdefault(client, []).append(alias)
    return data


def label(code):
    return f"{code} - {BY_ABBR[code]}"


def rows(pairs):
    return [{"state": label(code), "client": client} for code, client in pairs]


def find_states(text):
    """State codes for "CO", "colorado", "CO - Colorado", or a fragment like "new"."""
    both = spellings(text)
    if both:
        return [both[0]]
    t = norm(text)
    return [a for a, n in STATES if t and t in norm(n)]


def find_clients(text, names, aliases):
    """Client names matching the text exactly, else as part of the name or a spelling used in
    the other sheet (e.g. "Swiftwise" finds ShiftWise)."""
    t = norm(text)
    spelled = {n: [n] + aliases.get(n, []) for n in names}
    exact = [n for n, s in spelled.items() if any(norm(x) == t for x in s)]
    if exact:
        return exact
    return [n for n, s in spelled.items() if t and any(t in norm(x) for x in s)]


@login_required
def clients(request):
    data = load()
    by = request.GET.get("by", "state")
    by = by if by in ("state", "client") else "state"
    text = " ".join(request.GET.get("q", "").split())
    names = sorted({c for _, c in data["main"]}, key=str.casefold)
    result = None

    if text:
        if by == "state":
            codes = set(find_states(text))
            found = [p for p in data["main"] if p[0] in codes]
            heading = ", ".join(label(c) for c in sorted(codes)) if codes else text
        else:
            hit = set(find_clients(text, names, data["aliases"]))
            found = sorted((p for p in data["main"] if p[1] in hit),
                           key=lambda p: (p[1].casefold(), p[0]))
            heading = ", ".join(sorted(hit, key=str.casefold)) if hit else text
        result = {"heading": heading, "rows": rows(found), "count": len(found), "by": by}
    elif "q" in request.GET:
        result = {"empty": True, "by": by}

    return render(request, "clients/clients.html", {
        "tab": "all", "by": by, "q": text, "result": result,
        "state_options": [{"abbr": a, "name": n} for a, n in STATES],
        "client_options": [{"name": n, "aliases": data["aliases"].get(n, [])} for n in names],
        "totals": {"pairs": len(data["main"]), "clients": len(names),
                   "states": len({s for s, _ in data["main"]})},
    })


@login_required
def rightsourcing(request):
    data = load()
    pairs = data["rs"]
    groups = {}
    for code, client in pairs:
        groups.setdefault(label(code), []).append(client)
    return render(request, "clients/rightsourcing.html", {
        "tab": "rs", "rows": rows(pairs), "count": len(pairs),
        "states": len(groups), "clients": len({c for _, c in pairs}),
    })
