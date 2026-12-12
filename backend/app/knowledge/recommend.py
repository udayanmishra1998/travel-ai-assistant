"""Rank packages for a customer in code, so the cards shown don't depend on the model.

Score = what the customer asked for (destination, trip type, budget, month, length, from
matcher.parse_prefs) + interest themes (snow, beaches, palaces, nightlife...). The latest
message counts double, so "actually, Vietnam instead" wins over earlier turns. The model is
then told to describe the top picks in this order; it doesn't choose them.
"""
from __future__ import annotations

import re

from .catalogue import load_packages
from .matcher import _matches, parse_prefs

# Interest theme -> (customer words, {package id: how strongly the package offers it}).
# Product tags a travel company would keep for its catalogue; edit here when packages change.
THEMES: dict[str, tuple[str, dict[str, int]]] = {
    "snow and mountains": (r"snow\w*|mountains?|alps|alpine|glaciers?|hills?|cable cars?|scenic trains?",
                           {"PKG-EU-001": 3, "PKG-EU-002": 2, "PKG-IN-010": 1}),
    "beaches and islands": (r"beach\w*|islands?|seaside|sea|coast\w*|snorkel\w*|scuba|diving|lagoons?",
                            {"PKG-SA-006": 3, "PKG-SA-007": 3, "PKG-IN-012": 3, "PKG-EU-003": 2, "PKG-SA-009": 1}),
    "culture and history": (r"culture|cultural|history|historic\w*|heritage|forts?|palaces?|temples?|museums?|monuments?|architecture",
                            {"PKG-IN-011": 3, "PKG-EU-002": 2, "PKG-SA-009": 2, "PKG-EU-003": 1}),
    "nature and backwaters": (r"nature|greenery|tea|plantations?|backwaters?|houseboats?|wildlife|forests?|waterfalls?",
                              {"PKG-IN-010": 3, "PKG-SA-006": 1, "PKG-IN-012": 1}),
    "nightlife": (r"nightlife|party|parties|clubs?|clubbing|bars?|fun",
                  {"PKG-SA-007": 3, "PKG-ME-004": 2, "PKG-SA-009": 1}),
    "theme parks": (r"theme parks?|universal|zoos?|aquariums?|water parks?|disney|rides",
                    {"PKG-SA-008": 3, "PKG-ME-004": 2}),
    "desert and shopping": (r"desert|safari|dunes?|shopping|malls?|souks?",
                            {"PKG-ME-004": 3, "PKG-ME-005": 2}),
    "food": (r"food|foodie|cuisine|street food|culinary", {"PKG-SA-009": 2, "PKG-SA-007": 1, "PKG-EU-002": 1}),
    "cruise": (r"cruise|ha long|halong|boat trips?", {"PKG-SA-009": 3, "PKG-IN-010": 1}),
    "several countries": (r"several countries|multiple countries|many countries|multi[- ]country|two countries|countries",
                          {"PKG-EU-002": 3, "PKG-SA-008": 2}),
    "relaxed pace": (r"relax\w*|slow pace|easy pace|less walking|without much walking|not much walking|leisure\w*|senior|elderly|retired",
                     {"PKG-IN-010": 2, "PKG-SA-006": 1, "PKG-IN-012": 1, "PKG-ME-004": 1}),
    "adventure": (r"adventure|adrenaline|trek\w*|hiking|paragliding|rafting", {"PKG-EU-001": 2, "PKG-SA-007": 1, "PKG-IN-012": 1}),
}
CHEAP_RE = re.compile(r"\b(cheap\w*|budget|affordable|inexpensive|low cost|not too expensive|economical)\b", re.I)
ABROAD_RE = re.compile(r"\b(abroad|international|overseas|foreign|outside india)\b", re.I)
DOMESTIC_RE = re.compile(r"\b(in india|domestic|within india|india)\b", re.I)


def themes_in(text: str) -> list[str]:
    return [name for name, (rx, _) in THEMES.items() if re.search(rf"\b(?:{rx})\b", text, re.I)]


def has_signal(text: str) -> bool:
    """The message says something we can rank on."""
    p = parse_prefs(text)
    return bool(themes_in(text) or p.destinations or p.trip_type or p.budget or p.month or p.max_days
                or CHEAP_RE.search(text) or ABROAD_RE.search(text))


def recommend(turns: list[str], prices: dict[str, int] | None = None, k: int = 3) -> list[tuple[dict, int, list[str]]]:
    """Top-k (package, score, reasons) for the latest turn, using up to 3 earlier turns as context."""
    if not turns:
        return []
    latest, earlier = turns[-1], " ".join(turns[-4:-1])
    p_now, p_all = parse_prefs(latest), parse_prefs(" ".join(turns[-4:]))
    # A destination named now replaces earlier ones; other criteria accumulate over the conversation.
    p_all.destinations = p_now.destinations or p_all.destinations
    out = []
    for pkg in load_packages():
        if prices:
            pkg = {**pkg, "price": prices.get(pkg["id"], pkg["price"])}
        score, why = 0, []
        hay = f"{pkg['destination']} {pkg['countries']} {pkg['region']} {pkg['name']}".lower()
        if p_all.destinations:
            if any(d.lower() in hay for d in p_all.destinations):
                score += 12 if p_now.destinations else 8
                why.append(f"in {pkg['destination']}")
            else:
                score -= 6
        if p_all.trip_type:
            if p_all.trip_type in pkg["trip_type"].lower():
                score += 4
                why.append(f"suits {p_all.trip_type} trips")
            else:
                score -= 2
        for f in _matches(pkg, p_all):
            if f == "over budget":
                score -= 6
            elif f.startswith("no departure"):
                score -= 2
            elif f == "longer than requested":
                score -= 3
        if p_all.budget and pkg["price"] <= p_all.budget:
            score += 2
            why.append("within budget")
        if p_all.month and p_all.month in {int(d[5:7]) for d in pkg["departures"]}:
            score += 1
            why.append("departs that month")
        for text, weight in ((latest, 2), (earlier, 1)):
            for name in themes_in(text):
                if s := THEMES[name][1].get(pkg["id"]):
                    score += s * weight
                    if name not in " ".join(why):
                        why.append(name)
        all_text = " ".join(turns[-4:])
        if ABROAD_RE.search(all_text) and pkg["region"] == "India":
            score -= 8
        elif DOMESTIC_RE.search(latest) and not ABROAD_RE.search(all_text) and pkg["region"] == "India":
            score += 6
        out.append((pkg, score, why))
    cheap = bool(CHEAP_RE.search(" ".join(turns[-4:])))
    out.sort(key=lambda x: (-x[1], x[0]["price"] if cheap else 0, x[0]["price"]))
    return [x for x in out if x[1] > 0][:k]


def knows_who_or_what(turns: list[str]) -> bool:
    """We know who is travelling or what they want (trip type, place or interests)."""
    text = " ".join(turns[-4:])
    p = parse_prefs(text)
    return bool(p.trip_type or p.destinations or themes_in(text))


def block(recs: list[tuple[dict, int, list[str]]], ask: bool = False) -> str:
    lines = [f"{i}. {pkg['id']} {pkg['name']} | ₹{pkg['price']:,} per person | {pkg['nights']}N/{pkg['days']}D | "
             f"why: {', '.join(why) or 'closest overall match'}" for i, (pkg, _, why) in enumerate(recs, 1)]
    return ("\nRECOMMENDED FOR THIS CUSTOMER (ranked in code from the catalogue; the customer sees these as cards in this order)\n"
            + "\n".join(lines)
            + "\nDescribe these packages in this order, one or two sentences each on why they fit. Do not recommend other "
              "packages."
            + (" The customer hasn't said who is travelling or what they enjoy: after the picks, ask ONE short question "
               "about that (for example who's going and whether they prefer beaches, mountains or culture)." if ask else "")
            + " End with: PACKAGES: " + ", ".join(p["id"] for p, _, _ in recs))
