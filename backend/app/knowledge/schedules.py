"""Exact lookups over flight schedules, train schedules and hotels (CSV in data/).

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
HOTEL_WORDS = re.compile(r"\b(hotels?|stay|room|rooms|resort|accommodation|villa|where to stay|check-?in)\b", re.I)
REACH_WORDS = re.compile(r"\b(how (do i|to|can i|can we) (reach|get|go|travel)|reach|getting to|travel from)\b", re.I)

# alias -> canonical place keys (matched against city/station columns, lower-case substring)
ALIASES: dict[str, list[str]] = {
    "delhi": ["delhi"], "new delhi": ["delhi"], "mumbai": ["mumbai"], "bombay": ["mumbai"],
    "bengaluru": ["bengaluru"], "bangalore": ["bengaluru"], "hyderabad": ["hyderabad"], "chennai": ["chennai"],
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
    "andaman": ["andaman"], "port blair": ["port blair"], "havelock": ["havelock"],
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


def travel_demand(text: str, not_offered: list[str] | None = None) -> dict:
    """What travel lookup a question asks for, for demand analytics.

    Returns lookup_type ("flight" | "train" | "hotel" | "flight,train"), origin,
    destination, hotel_stars and lookup_found (1 = our data had rows, 0 = unmet).
    Empty dict if the question isn't a flight/train/hotel question.
    """
    want_f, want_t, want_h = bool(FLIGHT_WORDS.search(text)), bool(TRAIN_WORDS.search(text)), bool(HOTEL_WORDS.search(text))
    if not (want_f or want_t or want_h) and REACH_WORDS.search(text):
        want_f = want_t = True
    if not (want_f or want_t or want_h):
        return {}
    p = find_places(text)
    dest = p.dest_name or (not_offered[0] if not_offered else None)
    if not (dest or p.origin_name):
        return {}
    types = [k for k, w in (("flight", want_f), ("train", want_t), ("hotel", want_h)) if w]
    found = False
    if p.all and (p.dest or not dest):  # a destination we don't cover is unmet, whatever the origin
        found = (want_f and bool(lookup_flights(text, p))) or (want_t and bool(lookup_trains(text, p))) or (want_h and bool(lookup_hotels(text, p)))
    stars = re.search(r"\b([345])[\s-]*(star|\*)", text, re.I)
    return {
        "lookup_type": ",".join(types),
        "origin": p.origin_name if (want_f or want_t) else None,
        "destination_place": dest,
        "hotel_stars": int(stars.group(1)) if stars and want_h else None,
        "lookup_found": int(found),
    }


def _match(value: str, keys: list[str]) -> bool:
    v = value.lower()
    return any(k in v for k in keys)


def _fmt_flight(r: dict) -> str:
    stops = "non-stop" if r["stops"] == "0" else f"1 stop via {r['via']}"
    biz = f", business ₹{int(r['business_fare_inr']):,}" if r["business_fare_inr"] else ""
    return (f"- {r['airline']} {r['flight_no']}: {r['origin_city']} ({r['origin_code']}) {r['departure_local']} → "
            f"{r['destination_city']} ({r['destination_code']}) {r['arrival_local']} | {r['duration']}, {stops} | "
            f"{r['days_of_operation']} | economy from ₹{int(r['economy_fare_inr']):,}{biz} | bag {r['checkin_baggage']}")


def lookup_flights(text: str, p: Places) -> list[str]:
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
    key = (lambda r: int(r["economy_fare_inr"])) if re.search(r"cheap|lowest|budget", text, re.I) else (lambda r: (r["stops"], r["departure_local"]))
    out.sort(key=key)
    if not p.origin:  # spread across departure cities
        seen, spread = {}, []
        for r in out:
            if seen.get(r["origin_city"], 0) < 1:
                seen[r["origin_city"]] = seen.get(r["origin_city"], 0) + 1
                spread.append(r)
        out = spread
    return [_fmt_flight(r) for r in out[:8]]


def lookup_trains(text: str, p: Places) -> list[str]:
    rows = _rows("trains/train_schedules.csv")
    keys = p.origin + p.dest
    if not keys:
        return []
    if p.origin and p.dest:
        out = [r for r in rows if _match(r["from_station"], p.origin) and _match(r["to_station"], p.dest)]
    else:
        out = [r for r in rows if _match(r["from_station"], keys) or _match(r["to_station"], keys)]
    out.sort(key=lambda r: (r["from_station"], r["departure"]))
    return [
        f"- {r['train_name']} ({r['train_no']}): {r['from_station']} {r['departure']} → {r['to_station']} {r['arrival']} | "
        f"{r['duration']} | {r['days_of_operation']} | {r['classes_and_fares_inr']}"
        for r in out[:8]
    ]


def _night_budget(text: str) -> int | None:
    m = re.search(r"(under|below|within|less than|max|upto|up to|budget)\s*(?:of\s*)?(?:₹|rs\.?|inr)?\s*(\d[\d,]*)\s*(k)?", text, re.I)
    if not m:
        return None
    v = int(m.group(2).replace(",", ""))
    return v * 1000 if m.group(3) else v


def lookup_hotels(text: str, p: Places) -> list[str]:
    rows = _rows("hotels/hotels.csv")
    keys = p.dest + p.origin
    if not keys:
        return []
    out = [r for r in rows if _match(r["city"], keys)]
    if m := re.search(r"\b([345])[\s-]*(star|\*)", text, re.I):
        out = [r for r in out if r["stars"] == m.group(1)] or out
    if (b := _night_budget(text)) and b < 100000:
        out = [r for r in out if int(r["price_per_night_inr"]) <= b] or out
    if re.search(r"family|kids", text, re.I):
        out = [r for r in out if int(r["max_guests"]) >= 3] or out
    out.sort(key=lambda r: (r["city"], int(r["price_per_night_inr"])))
    return [
        f"- {r['hotel_name']} ({r['stars']}★, guest rating {r['guest_rating']}) – {r['city']}, {r['area']} | {r['room_type']} "
        f"₹{int(r['price_per_night_inr']):,}/night, up to {r['max_guests']} guests | breakfast {r['breakfast_included']} | "
        f"{r['free_cancellation']} | {r['amenities']}" + (f" | used in {r['used_in_packages']}" if r["used_in_packages"] else "")
        for r in out[:8]
    ]


def lookup(text: str) -> tuple[str, list[dict]]:
    """Return a prompt block with matching rows, and the sources used."""
    p = find_places(text)
    if not p.all:
        return "", []
    want_f, want_t, want_h = bool(FLIGHT_WORDS.search(text)), bool(TRAIN_WORDS.search(text)), bool(HOTEL_WORDS.search(text))
    if not (want_f or want_t or want_h) and REACH_WORDS.search(text):
        want_f = want_t = True
    blocks, sources = [], []
    for wanted, fn, title, src in [
        (want_f, lookup_flights, "FLIGHT SCHEDULES", "flights/flight_schedules.csv"),
        (want_t, lookup_trains, "TRAIN SCHEDULES", "trains/train_schedules.csv"),
        (want_h, lookup_hotels, "HOTELS", "hotels/hotels.csv"),
    ]:
        if not wanted:
            continue
        lines = fn(text, p)
        if lines:
            blocks.append(f"{title} (from our data; quote exactly, times are local):\n" + "\n".join(lines))
        else:
            blocks.append(f"{title}: no matching rows in our data for {', '.join(p.all)}.")
        sources.append({"source": src, "title": title.title(), "category": src.split("/")[0]})
    if not blocks:
        return "", []
    return "\n\n".join(blocks) + "\nThese are indicative schedules and rates; a travel consultant confirms live availability and books.", sources
