"""Exact lookups over flight, train and bus schedules and stays (CSV in data/).

Like the package matcher, this filters rows in code and hands the model a short
table, because small local models can't reliably pick rows out of hundreds.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..config import get_settings

FLIGHT_WORDS = re.compile(r"\b(flights?|fly|flying|airlines?|airfare|plane|non-?stop|direct flight)\b", re.I)
TRAIN_WORDS = re.compile(r"\b(trains?|rail|railway|express|sleeper)\b", re.I)
BUS_WORDS = re.compile(r"\b(bus|buses|volvo|coach(es)?|ksrtc|rsrtc|sleeper bus)\b", re.I)
HOTEL_WORDS = re.compile(
    r"\b(hotels?|stays?|room|rooms|resorts?|accommodation|villas?|where to stay|check-?in|homestays?|home stays?|guest ?houses?|"
    r"farm ?(stays?|houses?)|hostels?|dorms?|backpackers?|(serviced? )?apartments?|houseboats?|b&b|bnb|airbnb|pg|paying guest|"
    r"lodges?|cottages?|havelis?)\b", re.I)
# What kind of property the customer asked for -> property_type values in hotels.csv
STAY_TYPES: list[tuple[re.Pattern, list[str], str]] = [
    (re.compile(r"\b(pg|paying guest)s?\b", re.I), ["PG"], "PG / paying-guest accommodation"),
    (re.compile(r"\bhome ?stays?\b", re.I), ["Homestay"], "homestays"),
    (re.compile(r"\bfarm ?(stays?|houses?)\b", re.I), ["Farmstay"], "farmstays / farmhouses"),
    (re.compile(r"\b(guest ?houses?|b&b|bed and breakfast|pension)\b", re.I), ["Guesthouse"], "guesthouses"),
    (re.compile(r"\b(hostels?|dorms?|backpackers?)\b", re.I), ["Hostel"], "hostels"),
    (re.compile(r"\b(serviced? )?apartments?\b", re.I), ["Service apartment"], "service apartments"),
    (re.compile(r"\bhouseboats?\b", re.I), ["Houseboat"], "houseboats"),
    (re.compile(r"\bvillas?\b", re.I), ["Villa", "Villa resort"], "villas"),
    (re.compile(r"\b(heritage|palace|havelis?)\b", re.I), ["Heritage hotel", "Homestay"], "heritage stays"),
    (re.compile(r"\bresorts?\b", re.I), ["Resort", "Villa resort"], "resorts"),
    (re.compile(r"\bboutique\b", re.I), ["Boutique hotel"], "boutique hotels"),
]
HOTEL_LIKE = {"Hotel", "Resort", "Boutique hotel", "Heritage hotel", "Villa resort"}
REACH_WORDS = re.compile(r"\b(how (do i|to|can i|can we) (reach|get|go|travel)|reach|getting to|travel from)\b", re.I)

# alias -> canonical place keys (matched against city/station columns, lower-case substring)
ALIASES: dict[str, list[str]] = {
    "delhi": ["delhi"], "new delhi": ["delhi"], "mumbai": ["mumbai"], "bombay": ["mumbai"],
    "bengaluru": ["bengaluru"], "bangalore": ["bengaluru"], "hyderabad": ["hyderabad", "secunderabad"],
    "secunderabad": ["hyderabad", "secunderabad"], "chennai": ["chennai"],
    "madras": ["chennai"], "kolkata": ["kolkata"], "calcutta": ["kolkata"], "howrah": ["kolkata"],
    "zurich": ["zurich"], "switzerland": ["zurich", "lucerne", "interlaken", "zermatt"], "lucerne": ["lucerne"],
    "interlaken": ["interlaken"], "zermatt": ["zermatt"], "paris": ["paris"], "france": ["paris"],
    "rome": ["rome"], "venice": ["venice"], "florence": ["florence"], "italy": ["rome", "venice"],
    "athens": ["athens"], "santorini": ["santorini"], "greece": ["athens", "santorini"],
    "dubai": ["dubai"], "abu dhabi": ["abu dhabi"], "uae": ["dubai", "abu dhabi"],
    "bali": ["bali"], "denpasar": ["bali"], "ubud": ["ubud"], "seminyak": ["seminyak"],
    "phuket": ["phuket"], "krabi": ["krabi"], "bangkok": ["bangkok"], "thailand": ["bangkok", "phuket", "krabi"],
    "singapore": ["singapore"], "kuala lumpur": ["kuala lumpur"], "malaysia": ["kuala lumpur"], "ipoh": ["ipoh"],
    "hanoi": ["hanoi"], "ho chi minh": ["ho chi minh"], "saigon": ["ho chi minh"], "ha long": ["ha long"],
    "halong": ["ha long"], "vietnam": ["hanoi", "ho chi minh", "ha long"], "sapa": ["sapa"],
    "kochi": ["kochi"], "cochin": ["kochi"], "ernakulam": ["kochi"], "munnar": ["munnar"],
    "alleppey": ["alleppey", "alappuzha"], "alappuzha": ["alleppey", "alappuzha"], "trivandrum": ["thiruvananthapuram"],
    "thiruvananthapuram": ["thiruvananthapuram"], "kerala": ["kochi", "munnar", "alleppey", "alappuzha"],
    "jaipur": ["jaipur"], "udaipur": ["udaipur"], "jodhpur": ["jodhpur"], "agra": ["agra"],
    "rajasthan": ["jaipur", "udaipur", "jodhpur"], "goa": ["goa"], "darjeeling": ["darjeeling"],
    "andaman": ["andaman"], "port blair": ["port blair"], "havelock": ["havelock"], "manali": ["manali"],
}
ORIGIN_KEYS = {"delhi", "mumbai", "bengaluru", "hyderabad", "chennai", "kolkata"}


def _rows(name: str) -> list[dict]:
    return _load(name)


@lru_cache
def _load(name: str) -> list[dict]:
    path = get_settings().data_dir / name
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@dataclass
class Places:
    origin: list[str] = field(default_factory=list)
    dest: list[str] = field(default_factory=list)
    all: list[str] = field(default_factory=list)
    origin_name: str | None = None   # readable names for analytics, e.g. "Bengaluru"
    dest_name: str | None = None


# Readable name for an alias (analytics labels); default is Title Case of the alias.
DISPLAY = {
    "new delhi": "Delhi", "bombay": "Mumbai", "bangalore": "Bengaluru", "madras": "Chennai", "calcutta": "Kolkata",
    "howrah": "Kolkata", "denpasar": "Bali", "cochin": "Kochi", "ernakulam": "Kochi", "saigon": "Ho Chi Minh City",
    "ho chi minh": "Ho Chi Minh City", "halong": "Ha Long Bay", "ha long": "Ha Long Bay", "trivandrum": "Thiruvananthapuram",
    "alappuzha": "Alleppey", "uae": "UAE", "port blair": "Port Blair",
}


def display_name(alias: str) -> str:
    return DISPLAY.get(alias, alias.title())


def find_places(text: str) -> Places:
    t = text.lower()
    hits: list[tuple[int, str, list[str]]] = []
    for alias in sorted(ALIASES, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(alias)}\b", t):
            if not any(s <= m.start() < s + len(a) for s, a, _ in hits):
                hits.append((m.start(), alias, ALIASES[alias]))
    hits.sort()
    p = Places()
    origin_alias = dest_alias = None
    dest_pos = None
    for pos, alias, keys in hits:
        before = t[max(0, pos - 6):pos]
        if "from" in before:
            p.origin, origin_alias = keys, alias
        elif re.search(r"\b(to|for|in|at)\s*$", before) and not p.dest:
            p.dest, dest_alias, dest_pos = keys, alias, pos
        p.all.append(alias)
    for pos, alias, keys in hits:
        if alias in (origin_alias, dest_alias):
            continue
        # "Jaipur to Udaipur": a place right before "to <destination>" is the origin
        if not p.origin and p.dest != keys and (set(keys) & ORIGIN_KEYS or (dest_pos is not None and pos < dest_pos)):
            p.origin, origin_alias = keys, alias
        elif not p.dest:
            p.dest, dest_alias = keys, alias
    p.origin_name = display_name(origin_alias) if origin_alias else None
    p.dest_name = display_name(dest_alias) if dest_alias else None
    return p



FREE_STAY_RE = re.compile(r"\bstays?\s+(?:for\s+)?free\b|\bfree\s+stays?\b", re.I)


def wants(text: str) -> tuple[bool, bool, bool, bool]:
    """(flights, trains, buses, stays) the customer is asking about."""
    f, t, b, h = (bool(FLIGHT_WORDS.search(text)), bool(TRAIN_WORDS.search(text)),
                  bool(BUS_WORDS.search(text)), bool(HOTEL_WORDS.search(text)))
    if h and FREE_STAY_RE.search(text) and not re.search(r"\b(hotels?|resorts?|homestays?|hostels?|villas?)\b", text, re.I):
        h = False  # "can my kid stay free?" asks about an offer, not for hotels
    if b and not re.search(r"\b(trains?|rail|railway)\b", text, re.I):
        t = False  # "AC sleeper bus" is a bus, not a train
    if not (f or t or b or h) and REACH_WORDS.search(text):
        f = t = b = True
    return f, t, b, h


def travel_demand(text: str, not_offered: list[str] | None = None) -> dict:
    """What travel lookup a question asks for, for demand analytics.

    Returns lookup_type ("flight" | "train" | "bus" | "hotel", comma-joined if several),
    origin, destination, hotel_stars and lookup_found (1 = our data had rows, 0 = unmet).
    Empty dict if the question isn't a flight/train/bus/stay question.
    """
    want_f, want_t, want_b, want_h = wants(text)
    if not (want_f or want_t or want_b or want_h):
        return {}
    p = find_places(text)
    dest = p.dest_name or (not_offered[0] if not_offered else None)
    if not (dest or p.origin_name):
        return {}
    types = [k for k, w in (("flight", want_f), ("train", want_t), ("bus", want_b), ("hotel", want_h)) if w]
    found = False
    if p.all and (p.dest or not dest):  # a destination we don't cover is unmet, whatever the origin
        found = ((want_f and bool(lookup_flights(text, p))) or (want_t and bool(lookup_trains(text, p)))
                 or (want_b and bool(lookup_buses(text, p))) or (want_h and bool(lookup_hotels(text, p))))
    stars = re.search(r"\b([345])[\s-]*(star|\*)", text, re.I)
    return {
        "lookup_type": ",".join(types),
        "origin": p.origin_name if (want_f or want_t or want_b) else None,
        "destination_place": dest,
        "hotel_stars": int(stars.group(1)) if stars and want_h else None,
        "lookup_found": int(found),
    }


def _match(value: str, keys: list[str]) -> bool:
    v = value.lower()
    return any(k in v for k in keys)


def requested_count(text: str) -> int | None:
    """'top 5 flights', 'show 3 hotels' -> 5, 3 (capped at 10). None if no number was asked for ('5 star' is not one)."""
    m = re.search(r"\b(?:top|best|show|list|give|cheapest|any)?\s*(\d{1,2})(?![\s-]*(?:star|\*|night|day|n\b|d\b|k\b|pax|people|adults?|kids?))\s+(?:\w+\s+)?(?:flights?|trains?|buses|bus|options|hotels?|stays?|"
                  r"homestays?|hostels?|villas?|places|properties)\b", text, re.I) or re.search(r"\btop\s+(\d{1,2})\b", text, re.I)
    return max(1, min(10, int(m.group(1)))) if m else None


def _minutes(duration: str) -> int:
    h = re.search(r"(\d+)h", duration)
    m = re.search(r"(\d+)m", duration)
    return (int(h.group(1)) if h else 0) * 60 + (int(m.group(1)) if m else 0)


# ---------------- flights ----------------

def lookup_flights(text: str, p: Places) -> list[dict]:
    rows = _rows("flights/flight_schedules.csv")
    if not p.dest and not p.origin:
        return []
    out = [r for r in rows
           if (not p.dest or _match(r["destination_city"], p.dest))
           and (not p.origin or _match(r["origin_city"], p.origin))]
    if p.dest and not out and p.origin:  # maybe origin/destination swapped
        out = [r for r in rows if _match(r["destination_city"], p.origin) and _match(r["origin_city"], p.dest)]
    if re.search(r"non-?stop|direct", text, re.I):
        out = [r for r in out if r["stops"] == "0"] or out
    if re.search(r"cheap|lowest|budget", text, re.I):
        out.sort(key=lambda r: int(r["economy_fare_inr"]))
    elif re.search(r"fast|quick|shortest", text, re.I):
        out.sort(key=lambda r: _minutes(r["duration"]))
    else:
        out.sort(key=lambda r: (r["stops"], r["departure_local"]))
    if not p.origin:  # spread across departure cities
        seen: set[str] = set()
        out = [r for r in out if not (r["origin_city"] in seen or seen.add(r["origin_city"]))]
    return out


def flight_item(r: dict) -> dict:
    return {
        "id": r["flight_no"], "airline": r["airline"], "flight_no": r["flight_no"],
        "origin": r["origin_city"], "origin_code": r["origin_code"],
        "destination": r["destination_city"], "destination_code": r["destination_code"],
        "departure": r["departure_local"], "arrival": r["arrival_local"], "duration": r["duration"],
        "duration_min": _minutes(r["duration"]), "stops": int(r["stops"]), "via": r["via"] or None,
        "days": r["days_of_operation"], "fare": int(r["economy_fare_inr"]),
        "business_fare": int(r["business_fare_inr"]) if r["business_fare_inr"] else None, "baggage": r["checkin_baggage"],
    }


def _fmt_flight(r: dict) -> str:
    stops = "non-stop" if r["stops"] == "0" else f"1 stop via {r['via']}"
    biz = f", business ₹{int(r['business_fare_inr']):,}" if r["business_fare_inr"] else ""
    return (f"- {r['airline']} {r['flight_no']}: {r['origin_city']} ({r['origin_code']}) {r['departure_local']} → "
            f"{r['destination_city']} ({r['destination_code']}) {r['arrival_local']} | {r['duration']}, {stops} | "
            f"{r['days_of_operation']} | economy from ₹{int(r['economy_fare_inr']):,}{biz} | bag {r['checkin_baggage']}")


# ---------------- trains ----------------

def lookup_trains(text: str, p: Places) -> list[dict]:
    rows = _rows("trains/train_schedules.csv")
    keys = p.origin + p.dest
    if not keys:
        return []
    if p.origin and p.dest:
        out = [r for r in rows if _match(r["from_station"], p.origin) and _match(r["to_station"], p.dest)]
    else:
        out = [r for r in rows if _match(r["from_station"], keys) or _match(r["to_station"], keys)]
    out.sort(key=lambda r: (r["from_station"], r["departure"]))
    return out


def train_item(r: dict) -> dict:
    fares = []
    for part in r["classes_and_fares_inr"].split("|"):
        if ":" in part:
            cls, fare = part.split(":", 1)
            fares.append({"cls": cls.strip(), "fare": int(re.sub(r"[^\d]", "", fare))})
    return {
        "id": r["train_no"], "train_no": r["train_no"], "name": r["train_name"], "country": r["country"],
        "origin": r["from_station"], "origin_code": r["from_code"], "destination": r["to_station"], "destination_code": r["to_code"],
        "departure": r["departure"], "arrival": r["arrival"], "duration": r["duration"], "duration_min": _minutes(r["duration"]),
        "days": r["days_of_operation"], "fares": fares, "fare": min((x["fare"] for x in fares), default=None),
        "booking_note": r["booking_note"],
    }


def _fmt_train(r: dict) -> str:
    return (f"- {r['train_name']} ({r['train_no']}): {r['from_station']} {r['departure']} → {r['to_station']} {r['arrival']} | "
            f"{r['duration']} | {r['days_of_operation']} | {r['classes_and_fares_inr']}")


# ---------------- buses ----------------

def lookup_buses(text: str, p: Places) -> list[dict]:
    rows = _rows("buses/bus_schedules.csv")
    keys = p.origin + p.dest
    if not keys:
        return []
    if p.origin and p.dest:
        out = [r for r in rows if _match(r["from_city"], p.origin) and _match(r["to_city"], p.dest)]
    else:
        out = [r for r in rows if _match(r["from_city"], keys) or _match(r["to_city"], keys)]
    if re.search(r"\bsleeper\b", text, re.I):
        out = [r for r in out if "Sleeper" in r["bus_type"]] or out
    if re.search(r"\b(ac|a/c|volvo)\b", text, re.I):
        out = [r for r in out if "AC" in r["bus_type"] and "Non-AC" not in r["bus_type"]] or out
    out.sort(key=(lambda r: int(r["fare_inr"])) if re.search(r"cheap|lowest|budget", text, re.I) else (lambda r: (r["from_city"], r["departure"])))
    return out


def bus_item(r: dict) -> dict:
    return {
        "id": r["bus_id"], "operator": r["operator"], "bus_type": r["bus_type"],
        "origin": r["from_city"], "boarding_point": r["boarding_point"], "destination": r["to_city"], "drop_point": r["drop_point"],
        "departure": r["departure"], "arrival": r["arrival"], "duration": r["duration"], "duration_min": _minutes(r["duration"]),
        "days": r["days_of_operation"], "fare": int(r["fare_inr"]),
        "amenities": [a.strip() for a in r["amenities"].split(",") if a.strip()],
    }


def _fmt_bus(r: dict) -> str:
    return (f"- {r['operator']} – {r['bus_type']}: {r['from_city']} ({r['boarding_point']}) {r['departure']} → {r['to_city']} "
            f"({r['drop_point']}) {r['arrival']} | {r['duration']} | {r['days_of_operation']} | ₹{int(r['fare_inr']):,}")


# ---------------- stays ----------------

def _night_budget(text: str) -> int | None:
    m = re.search(r"(under|below|within|less than|max|upto|up to|budget)\s*(?:of\s*)?(?:₹|rs\.?|inr)?\s*(\d[\d,]*)\s*(k)?", text, re.I)
    if not m:
        return None
    v = int(m.group(2).replace(",", ""))
    return v * 1000 if m.group(3) else v


def requested_stay_types(text: str) -> tuple[list[str], str | None]:
    types, label = [], None
    for rx, ts, lab in STAY_TYPES:
        if rx.search(text):
            types += ts
            label = label or lab
    return types, label


def lookup_hotels(text: str, p: Places) -> list[dict]:
    """Stays (hotels, homestays, hostels, villas, ...) grouped per property."""
    rows = _rows("hotels/hotels.csv")
    keys = p.dest + p.origin
    if not keys:
        return []
    out = [r for r in rows if _match(r["city"], keys)]
    types, _ = requested_stay_types(text)
    if types:
        out = [r for r in out if r.get("property_type") in types]  # honest: none if we don't have that kind
    elif re.search(r"\bhotels?\b", text, re.I):
        out = [r for r in out if r.get("property_type", "Hotel") in HOTEL_LIKE] or out
    if m := re.search(r"\b([345])[\s-]*(star|\*)", text, re.I):
        out = [r for r in out if r["stars"] == m.group(1)] or out
    if (b := _night_budget(text)) and b < 100000:
        out = [r for r in out if int(r["price_per_night_inr"]) <= b] or out
    if re.search(r"family|kids", text, re.I):
        out = [r for r in out if int(r["max_guests"]) >= 3] or out
    props: dict[str, list[dict]] = {}
    for r in out:
        props.setdefault(r["hotel_id"], []).append(r)
    groups = list(props.values())
    if re.search(r"cheap|lowest|budget|under|below", text, re.I):
        groups.sort(key=lambda g: min(int(r["price_per_night_inr"]) for r in g))
    else:
        groups.sort(key=lambda g: (-float(g[0]["guest_rating"]), min(int(r["price_per_night_inr"]) for r in g)))
    return groups


def stay_item(g: list[dict]) -> dict:
    r = g[0]
    rooms = sorted(({"room_type": x["room_type"], "price": int(x["price_per_night_inr"]), "max_guests": int(x["max_guests"])} for x in g),
                   key=lambda x: x["price"])
    return {
        "id": r["hotel_id"], "name": r["hotel_name"], "property_type": r.get("property_type") or "Hotel",
        "city": r["city"], "country": r["country"], "area": r["area"],
        "stars": int(r["stars"]) if r["stars"] else None, "rating": float(r["guest_rating"]),
        "rooms": rooms, "fare": rooms[0]["price"], "breakfast": r["breakfast_included"] == "Yes",
        "free_cancellation": r["free_cancellation"], "amenities": [a.strip() for a in r["amenities"].split(",") if a.strip()],
        "in_packages": r["used_in_packages"] or None, "check_in": r["check_in"], "check_out": r["check_out"],
    }


def _fmt_stay(item: dict) -> str:
    stars = f"{item['stars']}★, " if item["stars"] else ""
    rooms = "; ".join(f"{x['room_type']} ₹{x['price']:,}/night (up to {x['max_guests']})" for x in item["rooms"])
    return (f"- {item['name']} ({item['property_type']}, {stars}guest rating {item['rating']}) – {item['city']}, {item['area']} | "
            f"{rooms} | breakfast {'Yes' if item['breakfast'] else 'No'} | {item['free_cancellation']} | {', '.join(item['amenities'])}")


# ---------------- combined ----------------

def _route_title(kind: str, p: Places, text: str) -> str:
    if kind == "stays":
        _, label = requested_stay_types(text)
        where = p.dest_name or p.origin_name or ""
        label = label or ("hotels" if re.search(r"\bhotels?\b", text, re.I) else "stays")
        return f"{label[0].upper() + label[1:]} in {where}".strip()
    label = {"flights": "Flights", "trains": "Trains", "buses": "Buses"}[kind]
    if p.origin_name and p.dest_name:
        return f"{label} · {p.origin_name} → {p.dest_name}"
    return f"{label} · {p.dest_name or p.origin_name}"


_NOT_PLACES = {"book", "go", "travel", "reach", "visit", "get", "see", "fly", "the", "a", "an", "my", "our", "your", "me",
               "us", "india", "stay", "do", "be", "check", "know", "find", "and", "from", "any", "some"}


def unknown_destination(text: str, p: Places, not_offered: list[str] | None = None) -> str | None:
    """A destination the customer named that our schedules don't cover ('flights to Tokyo')."""
    if p.dest:
        return None
    if not_offered:
        return not_offered[0]
    m = re.search(r"\b(?:to|in|for|reach|visit)\s+([A-Za-z][A-Za-z]+(?:\s+[A-Z][a-z]+)?)", text)
    if m and m.group(1).lower() not in ALIASES and m.group(1).split()[0].lower() not in _NOT_PLACES:
        return m.group(1).title()
    return None


def lookup(text: str, not_offered: list[str] | None = None) -> tuple[str, list[dict], list[dict]]:
    """Matching rows for the question: (prompt block, sources used, structured results for UI cards)."""
    p = find_places(text)
    if not p.all:
        return "", [], []
    missing_dest = unknown_destination(text, p, not_offered)
    want_f, want_t, want_b, want_h = wants(text)
    reach_only = not (FLIGHT_WORDS.search(text) or TRAIN_WORDS.search(text) or BUS_WORDS.search(text) or HOTEL_WORDS.search(text))
    asked = requested_count(text)
    n = asked or 6
    blocks, sources, results = [], [], []
    specs = [
        (want_f, "flights", lookup_flights, flight_item, _fmt_flight, "FLIGHT SCHEDULES", "flights/flight_schedules.csv"),
        (want_t, "trains", lookup_trains, train_item, _fmt_train, "TRAIN SCHEDULES", "trains/train_schedules.csv"),
        (want_b, "buses", lookup_buses, bus_item, _fmt_bus, "BUS SCHEDULES", "buses/bus_schedules.csv"),
        (want_h, "stays", lookup_hotels, stay_item, None, "STAYS", "hotels/hotels.csv"),
    ]
    for wanted, kind, find, to_item, fmt, title, src in specs:
        if not wanted:
            continue
        rows = [] if missing_dest else find(text, p)  # never show "from Delhi to anywhere" for an uncovered destination
        if not rows and reach_only:
            continue  # "how do I reach X": only mention modes we actually have
        if rows:
            shown = rows[:n]
            items = [to_item(r) for r in shown]
            lines = [_fmt_stay(i) for i in items] if kind == "stays" else [fmt(r) for r in shown]
            more = f" Showing {len(shown)} of {len(rows)}." if len(rows) > len(shown) else ""
            fewer = f" The customer asked for {asked} but our data has only {len(rows)}: say so." if asked and len(rows) < asked else ""
            blocks.append(f"{title} (from our data; quote exactly, times are local).{more}{fewer}\n" + "\n".join(lines))
            results.append({"kind": kind, "title": _route_title(kind, p, text), "total": len(rows), "items": items})
        else:
            _, label = requested_stay_types(text) if kind == "stays" else (None, None)
            what = label or title.lower()
            blocks.append(f"{title}: we have no {what} in our data for {', '.join(p.all)}. Say so honestly and offer a consultant.")
            # Empty result: not shown as a card, but lets the assistant say exactly what's missing.
            where = missing_dest or (_route_title(kind, p, text).split("·")[-1].strip() if kind != "stays" else (p.dest_name or p.origin_name or ""))
            if missing_dest:
                blocks[-1] = f"{title}: we have no {what} to {missing_dest} in our data. Say so honestly and offer a consultant."
            results.append({"kind": kind, "title": _route_title(kind, p, text), "total": 0, "items": [], "missing": what,
                            "where": where})
        sources.append({"source": src, "title": title.title(), "category": src.split("/")[0]})
    if not blocks and reach_only and (missing_dest or (p.origin and p.dest)):
        # "Travel from Delhi to X": no flight, train or bus at all. Say so instead of handing the model nothing.
        modes = [m for m, w in (("flights", want_f), ("trains", want_t), ("buses", want_b)) if w]
        what = ", ".join(modes[:-1]) + f" or {modes[-1]}" if len(modes) > 1 else (modes[0] if modes else "routes")
        where = missing_dest or f"{p.origin_name} → {p.dest_name}"
        blocks.append(f"TRAVEL OPTIONS: we have no {what} for {where} in our data. Say so honestly and offer a consultant.")
        results.append({"kind": "flights", "title": where, "total": 0, "items": [], "missing": what, "where": where})
        sources.append({"source": "flights/flight_schedules.csv", "title": "Flight Schedules", "category": "flights"})
    if not blocks:
        return "", [], []
    return ("\n\n".join(blocks) + "\nThese are indicative schedules and rates; a travel consultant confirms live availability and books.",
            sources, results)
