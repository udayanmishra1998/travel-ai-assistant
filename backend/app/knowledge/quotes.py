"""Exact trip quotes: package price x travellers, single supplement, and promotions applied by rule.

The model only phrases these numbers. Everything here comes from packages_master.csv
(price, single supplement, departures) and promotions/current_offers.xlsx (validity
window, applicable packages, benefit, conditions).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from functools import lru_cache

from openpyxl import load_workbook

from ..config import get_settings

WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_N = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
ADULTS_RE = re.compile(_N + r"\s*(?:adults?|people|persons?|pax|travell?ers|guests|of us|friends)\b", re.I)
KIDS_RE = re.compile(_N + r"\s*(?:kids?|child(?:ren)?|infants?)\b", re.I)
FAMILY_RE = re.compile(r"\b(?:family|group|party|team) of\s+" + _N, re.I)
COUPLE_RE = re.compile(r"\b(couple|two of us|honeymoon|my (wife|husband|partner|spouse)|newly ?weds?)\b", re.I)
SOLO_RE = re.compile(r"\b(solo|alone|just me|by myself|single (traveller|person|occupancy)|one person|1 person)\b", re.I)

COST_RE = re.compile(
    r"\b(total|quote|how much (will|would|does|is|for)|cost (for|of)|price for|what('?s| is| will be) the (price|cost)|"
    r"for \d+ (adults?|people|persons?|pax|travell?ers)|per couple|for (a|the) couple|for (my|our) family|single supplement)\b", re.I)
OFFER_RE = re.compile(r"\b(offers?|discounts?|deals?|promo(tion)?s?|sale|coupons?|savings?|cheaper|stays? (?:for )?free|free stays?|complimentary)\b", re.I)


def _num(s: str) -> int:
    return WORD_NUM.get(s.lower(), None) or int(s)


def travellers(text: str) -> tuple[int, int, bool]:
    """(adults, children, assumed). Defaults to 2 adults on twin sharing when not stated."""
    kids = sum(_num(m.group(1)) for m in KIDS_RE.finditer(text))
    if m := ADULTS_RE.search(text):
        return _num(m.group(1)), kids, False
    if m := FAMILY_RE.search(text):
        total = _num(m.group(1))
        return (max(total - kids, 1), kids, False) if kids else (total, 0, False)
    if SOLO_RE.search(text):
        return 1, kids, False
    if COUPLE_RE.search(text):
        return 2, kids, False
    return 2, kids, True


def _to_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


@lru_cache
def promotions() -> list[dict]:
    path = get_settings().data_dir / "promotions" / "current_offers.xlsx"
    ws = load_workbook(path, read_only=True, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h).strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        if not any(r):
            continue
        d = dict(zip(head, r))
        out.append({"id": d["promo_id"], "title": d["title"], "description": d["description"] or "",
                    "benefit": str(d["benefit"] or ""), "valid_from": _to_date(d["valid_from"]),
                    "valid_to": _to_date(d["valid_to"]), "applies_to": str(d["applicable_packages"] or ""),
                    "conditions": str(d["conditions"] or "")})
    return out


def _applies_to(promo: dict, pkg: dict) -> bool:
    a = promo["applies_to"]
    if "all packages" in a.lower():
        return True
    if "honeymoon" in a.lower():
        return "honeymoon" in pkg["trip_type"].lower()
    ids = re.findall(r"PKG-[A-Z]{2}-\d{3}", a)
    if ids:
        return pkg["id"] in ids
    return pkg["region"].lower() in [x.strip().lower() for x in a.split(",")]


def _fmt(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def offers_for(pkg: dict, adults: int, children: int, today: date | None = None) -> list[dict]:
    """Every promotion for this package with its status and, when it applies, the saving for this group."""
    today = today or date.today()
    total_people = adults + children
    base = pkg["price"] * adults
    out = []
    for p in promotions():
        if not _applies_to(p, pkg):
            continue
        window = f"{_fmt(p['valid_from'])} to {_fmt(p['valid_to'])}"
        status = "active" if p["valid_from"] <= today <= p["valid_to"] else "upcoming" if today < p["valid_from"] else "expired"
        o = {"id": p["id"], "title": p["title"], "benefit": p["benefit"], "conditions": p["conditions"],
             "description": p["description"], "window": window, "status": status, "saving": 0, "applies": False, "why": ""}
        b = p["benefit"].lower()
        if status != "active":
            o["why"] = f"bookable {window}" if status == "upcoming" else f"ended {_fmt(p['valid_to'])}"
        elif m := re.match(r"(\d+)%", b):
            days_ahead = int(re.search(r"(\d+)\+?\s*days", p["description"]).group(1)) if re.search(r"(\d+)\+?\s*days", p["description"]) else 0
            ok = [d for d in pkg["departures"] if (_to_date(d) - today).days >= days_ahead]
            if ok:
                o.update(applies=True, saving=round(base * int(m.group(1)) / 100),
                         why=f"departures from {_fmt(_to_date(ok[0]))} onwards, booked {days_ahead}+ days ahead" if days_ahead else "")
            else:
                o["why"] = f"no departure is {days_ahead}+ days away"
        elif m := re.search(r"inr\s*([\d,]+)\s*per (person|couple)", b):
            amt = int(m.group(1).replace(",", ""))
            min_group = int(g.group(1)) if (g := re.search(r"(?:groups? of|of)\s*(\d+)\s*\+?", p["title"] + " " + p["description"], re.I)) else 0
            if min_group and total_people < min_group:
                o["why"] = f"needs {min_group}+ travellers"
            else:
                units = adults if m.group(2) == "person" else adults // 2
                if units:
                    o.update(applies=True, saving=amt * units)
                else:
                    o["why"] = "per couple: needs 2 adults"
        elif "child" in b:
            if children:
                o.update(applies=True, why="one child under 6 sharing the parents' room stays free (child age confirmed by consultant)")
            else:
                o["why"] = "for families with a child under 6"
        else:  # freebie
            o.update(applies=True, why="included perk, no price change")
        out.append(o)
    return out


def quote(pkg: dict, text: str, today: date | None = None) -> dict:
    """Price breakdown for the travellers in the text, with the best applicable money-off offer."""
    adults, children, assumed = travellers(text)
    singles = adults % 2  # odd adult out needs a single room
    lines = [{"label": f"{adults} adult{'s' if adults != 1 else ''} × ₹{pkg['price']:,} (per person, twin sharing)",
              "amount": adults * pkg["price"]}]
    if singles:
        lines.append({"label": "Single supplement (1 room for one adult)", "amount": pkg["single_supplement"] * singles})
    subtotal = sum(line["amount"] for line in lines)
    offers = offers_for(pkg, adults, children, today)
    money = [o for o in offers if o["applies"] and o["saving"] > 0]
    best = max(money, key=lambda o: o["saving"], default=None)
    notes = []
    if children:
        notes.append(f"{children} child{'ren' if children > 1 else ''}: child prices are confirmed by a consultant (not in our price list).")
    if assumed:
        notes.append("Assumed 2 adults sharing a room; tell me your group size for an exact total.")
    if len(money) > 1:
        notes.append("Best offer applied; a consultant confirms whether offers can be combined.")
    notes.append("Flights, visas and other exclusions are not included unless the package says so.")
    total = subtotal - (best["saving"] if best else 0)
    return {
        "package": {"id": pkg["id"], "name": pkg["name"], "destination": pkg["destination"],
                    "nights": pkg["nights"], "days": pkg["days"], "photo": pkg.get("photo"), "image": pkg["image"]},
        "adults": adults, "children": children, "assumed": assumed,
        "lines": lines, "subtotal": subtotal,
        "discount": {"title": best["title"], "amount": best["saving"], "conditions": best["conditions"], "why": best["why"]} if best else None,
        "total": total, "per_adult": round(total / adults) if adults else total,
        "offers": offers, "notes": notes, "held_until": pkg.get("held_until"),
    }


def quote_block(q: dict) -> str:
    """Prompt text: exact figures the model must use as-is."""
    p = q["package"]
    rows = [f"- {line['label']}: ₹{line['amount']:,}" for line in q["lines"]]
    if q["discount"]:
        why = f" ({q['discount']['why']})" if q["discount"]["why"] else ""
        rows.append(f"- {q['discount']['title']}{why}: -₹{q['discount']['amount']:,}")
    rows.append(f"- TOTAL: ₹{q['total']:,} (₹{q['per_adult']:,} per adult)")
    offers = [f"- {o['title']} ({o['benefit']}): {'APPLIES' if o['applies'] else 'does not apply'}"
              f"{': ' + o['why'] if o['why'] else ''}. Conditions: {o['conditions']}" for o in q["offers"]]
    return (f"\n\nPRICE QUOTE for {p['name']} (computed in code; quote these exact figures, never recalculate):\n"
            + "\n".join(rows)
            + ("\nOFFERS FOR THIS PACKAGE (status computed for today's date):\n" + "\n".join(offers) if offers else
               "\nNo current promotion applies to this package.")
            + ("\n" + " ".join(q["notes"]) if q["notes"] else "")
            + "\nThe customer sees this breakdown as a quote card. Summarise in 1-2 sentences; don't list every line.")


def offers_overview(today: date | None = None) -> str:
    """All promotions with today's status, for general 'any offers?' questions."""
    today = today or date.today()
    rows = []
    for p in promotions():
        status = ("active now" if p["valid_from"] <= today <= p["valid_to"] else
                  f"starts {_fmt(p['valid_from'])}" if today < p["valid_from"] else "ended")
        rows.append(f"- {p['title']}: {p['benefit']} on {p['applies_to']}; {status} (valid {_fmt(p['valid_from'])} to "
                    f"{_fmt(p['valid_to'])}). Conditions: {p['conditions']}")
    return ("\n\nPROMOTIONS (status computed for today, " + _fmt(today) + "; only call an offer available if it is "
            "active now):\n" + "\n".join(rows))
