"""US states and DC, for the State filter."""
import re

STATES = [
    ("AL", "Alabama"), ("AK", "Alaska"), ("AZ", "Arizona"), ("AR", "Arkansas"),
    ("CA", "California"), ("CO", "Colorado"), ("CT", "Connecticut"), ("DE", "Delaware"),
    ("DC", "District of Columbia"), ("FL", "Florida"), ("GA", "Georgia"), ("HI", "Hawaii"),
    ("ID", "Idaho"), ("IL", "Illinois"), ("IN", "Indiana"), ("IA", "Iowa"),
    ("KS", "Kansas"), ("KY", "Kentucky"), ("LA", "Louisiana"), ("ME", "Maine"),
    ("MD", "Maryland"), ("MA", "Massachusetts"), ("MI", "Michigan"), ("MN", "Minnesota"),
    ("MS", "Mississippi"), ("MO", "Missouri"), ("MT", "Montana"), ("NE", "Nebraska"),
    ("NV", "Nevada"), ("NH", "New Hampshire"), ("NJ", "New Jersey"), ("NM", "New Mexico"),
    ("NY", "New York"), ("NC", "North Carolina"), ("ND", "North Dakota"), ("OH", "Ohio"),
    ("OK", "Oklahoma"), ("OR", "Oregon"), ("PA", "Pennsylvania"), ("RI", "Rhode Island"),
    ("SC", "South Carolina"), ("SD", "South Dakota"), ("TN", "Tennessee"), ("TX", "Texas"),
    ("UT", "Utah"), ("VT", "Vermont"), ("VA", "Virginia"), ("WA", "Washington"),
    ("WV", "West Virginia"), ("WI", "Wisconsin"), ("WY", "Wyoming"),
]
BY_ABBR = {a: n for a, n in STATES}
BY_NAME = {n.casefold(): a for a, n in STATES}


def spellings(text):
    """Both spellings (abbreviation, full name) when `text` is a state in the form the
    suggestion list inserts ("CO - Colorado"), an abbreviation or a full name. Else None."""
    text = " ".join(text.split())
    m = re.fullmatch(r"([A-Za-z]{2}) - (.+)", text)
    if m and BY_ABBR.get(m.group(1).upper(), "").casefold() == m.group(2).casefold():
        text = m.group(1)
    if text.upper() in BY_ABBR:
        return text.upper(), BY_ABBR[text.upper()]
    if text.casefold() in BY_NAME:
        abbr = BY_NAME[text.casefold()]
        return abbr, BY_ABBR[abbr]
    return None


def canonical(text):
    """"CO - Colorado" for any spelling of a state, else the text unchanged."""
    both = spellings(text)
    return f"{both[0]} - {both[1]}" if both else " ".join(text.split())


def split_states(raw):
    """Distinct state entries from comma-separated text, in the order typed. Every spelling of
    one state counts once ("CO", "colorado" and "CO - Colorado" are the same)."""
    seen, out = set(), []
    for part in (raw or "").split(","):
        part = " ".join(part.split())
        if not part:
            continue
        entry = canonical(part)
        if entry.casefold() not in seen:
            seen.add(entry.casefold())
            out.append(entry)
    return out
