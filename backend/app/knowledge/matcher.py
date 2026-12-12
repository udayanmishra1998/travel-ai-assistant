"""Deterministic package filtering from the customer's words.

Small local LLMs are unreliable at price and date arithmetic, so we extract
budget, month, trip type, duration and destination with rules and filter the
catalogue in code. The LLM then only has to explain the results.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .catalogue import load_packages

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MONTH_ALIASES = {m[:3]: i + 1 for i, m in enumerate(MONTHS)} | {m: i + 1 for i, m in enumerate(MONTHS)}

TRIP_TYPES = {
    "honeymoon": ["honeymoon", "couple", "romantic", "anniversary", "wife", "husband", "partner"],
    "family": ["family", "kids", "children", "child", "parents"],
    "group": ["group", "friends"],
}

AMOUNT_RE = re.compile(
    r"(?P<num>\d+(?:[.,]\d+)*)\s*(?P<unit>lakhs?|lacs?|l\b|k\b|thousand)?", re.IGNORECASE
)
BUDGET_CUE_RE = re.compile(r"(under|below|within|less than|upto|up to|max(?:imum)?|budget(?: of| is)?|around|about|₹|rs\.?|inr)", re.I)
NIGHTS_RE = re.compile(r"(\d+)\s*(?:nights?|n\b)", re.I)
DAYS_RE = re.compile(r"(\d+)\s*(?:days?|d\b)", re.I)
WEEK_RE = re.compile(r"\b(a|one|1|two|2)\s*weeks?\b", re.I)


# Popular destinations we have no package for: detected so the bot is honest
# and so analytics can report unmet demand.
NOT_OFFERED = [
    "Japan", "Maldives", "Bhutan", "Nepal", "Sri Lanka", "Mauritius", "Seychelles", "Australia", "New Zealand",
    "Turkey", "Egypt", "Kenya", "South Africa", "Spain", "Portugal", "UK", "London", "Scotland", "Iceland",
    "Norway", "Finland", "Austria", "Germany", "Netherlands", "USA", "America", "Canada", "Hong Kong",
    "South Korea", "Korea", "China", "Cambodia", "Philippines", "Kashmir", "Ladakh", "Leh", "Goa",
    "Himachal", "Manali", "Shimla", "Sikkim", "Darjeeling", "Meghalaya", "Uttarakhand", "Rishikesh", "Ooty",
    "Coorg", "Lakshadweep", "Azerbaijan", "Georgia", "Kazakhstan", "Uzbekistan", "Oman", "Jordan", "Russia",
    # cities, so route and hotel searches for them are captured as unmet demand
    "Tokyo", "Kyoto", "Osaka", "Colombo", "Kathmandu", "Istanbul", "Cappadocia", "Sydney", "Melbourne",
    "Seoul", "Paro", "Thimphu", "Srinagar", "Gulmarg", "Baku", "Tbilisi", "Almaty", "Cairo", "Nairobi", "Cape Town",
    "Barcelona", "Madrid", "Lisbon", "Amsterdam", "Prague", "Vienna", "Reykjavik", "New York", "Toronto",
]


@dataclass
class Prefs:
    budget: int | None = None
    month: int | None = None
    trip_type: str | None = None
    max_days: int | None = None
    destinations: list[str] = field(default_factory=list)
    not_offered: list[str] = field(default_factory=list)

    def any(self) -> bool:
        return any([self.budget, self.month, self.trip_type, self.max_days, self.destinations, self.not_offered])

    def describe(self) -> str:
        parts = []
        if self.budget:
            parts.append(f"budget ≤ ₹{self.budget:,} per person")
        if self.month:
            parts.append(f"travel in {MONTHS[self.month - 1].title()}")
        if self.trip_type:
            parts.append(f"trip type {self.trip_type}")
        if self.max_days:
            parts.append(f"about {self.max_days} days")
        if self.destinations:
            parts.append("destination " + "/".join(self.destinations))
        return ", ".join(parts)


def _to_inr(num: str, unit: str | None) -> int | None:
    try:
        v = float(num.replace(",", ""))
    except ValueError:
        return None
    unit = (unit or "").lower()
    if unit.startswith(("lakh", "lac")) or unit == "l":
        v *= 100_000
    elif unit in ("k", "thousand"):
        v *= 1_000
    return int(v) if v >= 10_000 else None  # ignore small numbers (days, people)


def _parse_budget(text: str) -> int | None:
    best = None
    for m in AMOUNT_RE.finditer(text):
        val = _to_inr(m.group("num"), m.group("unit"))
        if val is None:
            continue
        has_unit = bool(m.group("unit"))
        cue = BUDGET_CUE_RE.search(text[max(0, m.start() - 20):m.start() + 1])
        if has_unit or cue:
            best = val
    return best


def _destination_terms() -> dict[str, str]:
    """Lower-case term -> canonical destination label, from catalogue fields."""
    terms = {}
    for p in load_packages():
        for raw in [p["destination"], p["countries"], p["region"]]:
            for t in re.split(r",|/|&|\band\b", raw):
                t = t.strip().lower()
                if len(t) > 2:
                    terms[t] = t.title()
    terms.update({"europe": "Europe", "schengen": "Europe","uae": "UAE", "abu dhabi": "Abu Dhabi", "santorini": "Greece", "paris": "France", "phuket": "Thailand", "krabi": "Thailand",
                  # regions customers say but the package rows only list by city
                  "rajasthan": "Rajasthan", "kerala": "Kerala", "andaman": "Andaman", "andamans": "Andaman",
                  "backwaters": "Kerala", "swiss": "Switzerland", "zurich": "Switzerland", "lucerne": "Switzerland",
                  "athens": "Greece", "venice": "Italy", "rome": "Italy", "ubud": "Bali", "hanoi": "Vietnam",
                  "kuala lumpur": "Malaysia"})
    return terms


def parse_prefs(text: str) -> Prefs:
    t = text.lower()
    p = Prefs(budget=_parse_budget(t))
    for word in re.findall(r"[a-z]+", t):
        if word in MONTH_ALIASES and not (word == "may" and re.search(r"\bmay (i|we|you|be)\b", t)):
            p.month = MONTH_ALIASES[word]
    for tt, kws in TRIP_TYPES.items():
        if any(re.search(rf"\b{k}\b", t) for k in kws):
            p.trip_type = tt
    if m := NIGHTS_RE.search(t):
        p.max_days = int(m.group(1)) + 1
    elif m := DAYS_RE.search(t):
        p.max_days = int(m.group(1))
    elif m := WEEK_RE.search(t):
        p.max_days = 7 if m.group(1) in ("a", "one", "1") else 14
    for term, label in _destination_terms().items():
        if re.search(rf"\b{re.escape(term)}\b", t) and label not in p.destinations:
            p.destinations.append(label)
    for name in NOT_OFFERED:
        if re.search(rf"\b{re.escape(name.lower())}\b", t) and name not in p.not_offered:
            p.not_offered.append(name)
    return p


def _season_months(season: str) -> set[int]:
    months = set()
    for part in season.split(","):
        names = [MONTH_ALIASES.get(w[:3].lower()) for w in re.findall(r"[A-Za-z]+", part)]
        names = [n for n in names if n]
        if len(names) == 2:
            a, b = names
            months |= {((a - 1 + i) % 12) + 1 for i in range((b - a) % 12 + 1)}
        months |= set(names)
    return months


def _matches(pkg: dict, p: Prefs) -> list[str]:
    """Return reasons it fails (empty list = match)."""
    fails = []
    if p.budget and pkg["price"] > p.budget:
        fails.append("over budget")
    if p.month:
        dep_months = {int(d[5:7]) for d in pkg["departures"]}
        if p.month not in dep_months:
            in_season = p.month in _season_months(pkg["best_season"])
            fails.append("in season but no fixed departure that month (consultant can check)" if in_season else "no departure that month")
    if p.trip_type and p.trip_type not in pkg["trip_type"].lower():
        fails.append("different trip type")
    if p.max_days and pkg["days"] > p.max_days + 2:
        fails.append("longer than requested")
    if p.destinations:
        hay = f"{pkg['destination']} {pkg['countries']} {pkg['region']} {pkg['name']}".lower()
        if not any(d.lower() in hay for d in p.destinations):
            fails.append("different destination")
    return fails


def match_packages(p: Prefs, prices: dict[str, int] | None = None) -> tuple[list[dict], list[tuple[dict, list[str]]]]:
    """Exact matches (cheapest first) and near misses (failing one criterion)."""
    exact, near = [], []
    for pkg in load_packages():
        if prices:  # live prices, so budget filtering uses what the customer will actually pay
            pkg = {**pkg, "price": prices.get(pkg["id"], pkg["price"])}
        f = _matches(pkg, p)
        if not f:
            exact.append(pkg)
        elif len(f) == 1:
            near.append((pkg, f))
    exact.sort(key=lambda x: x["price"])
    near.sort(key=lambda x: x[0]["price"])
    return exact, near


def matches_block(text: str, prices: dict[str, int] | None = None) -> str:
    p = parse_prefs(text)
    if not p.any():
        return ""
    exact, near = match_packages(p, prices)

    def line(pkg, extra=""):
        deps = ", ".join(pkg["departures"])
        return f"- {pkg['id']} {pkg['name']} | ₹{pkg['price']:,} | {pkg['nights']}N/{pkg['days']}D | {pkg['trip_type']} | departures {deps}{extra}"

    out = []
    if p.not_offered:
        out.append(
            f"We currently have NO packages for: {', '.join(p.not_offered)}. Say this honestly, "
            "offer to pass the request to a travel consultant for a custom trip, and suggest similar packages we do have."
        )
        if not (p.destinations or p.budget or p.trip_type or p.month):
            return "\n".join(out)
    if p.describe():
        out.append(f"Customer criteria detected: {p.describe()}.")
    if exact:
        out.append("Packages that MEET all criteria (recommend these first):")
        out += [line(x) for x in exact[:4]]
    else:
        out.append("NO package meets all criteria. Say so honestly.")
    if near:
        out.append("Close alternatives (each misses one criterion, mention the trade-off):")
        out += [line(x, f" | misses: {f[0]}") for x, f in near[:3]]
    return "\n".join(out)
