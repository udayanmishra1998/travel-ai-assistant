"""Structured package catalogue from packages_master.csv: the source of truth for prices and dates."""
from __future__ import annotations

import csv
from functools import lru_cache

from ..config import get_settings
from .photos import package_photo


def _split(v: str) -> list[str]:
    return [x.strip() for x in v.split("|") if x.strip()]


@lru_cache
def load_packages() -> list[dict]:
    path = get_settings().data_dir / "packages" / "packages_master.csv"
    out = []
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pid = r["package_id"]
            slug = next((p.stem for p in (path.parent).glob(f"{pid}_*.pdf")), pid)
            out.append({
                "id": pid,
                "name": r["name"],
                "destination": r["destination"],
                "region": r["region"],
                "countries": r["countries"],
                "nights": int(r["nights"]),
                "days": int(r["days"]),
                "trip_type": r["trip_type"],
                "price": int(r["price_per_person_twin_inr"]),
                "single_supplement": int(r["single_supplement_inr"]),
                "flights": r["flight_status"],
                "visa": r["visa"],
                "hotels": _split(r["hotels"]),
                "inclusions": _split(r["inclusions"]),
                "exclusions": _split(r["exclusions"]),
                "departures": _split(r["departure_dates"]),
                "best_season": r["best_season"],
                "image": f"/api/media/{slug}_hero.jpg",
                "photo": package_photo(pid),  # real destination photo + credit; image stays as fallback
            })
    return out


def packages_for_destination(dest: str) -> list[dict]:
    d = dest.lower()
    return [p for p in load_packages() if d in f"{p['destination']} {p['countries']} {p['region']} {p['name']}".lower()]


def get_package(pid: str) -> dict | None:
    return next((p for p in load_packages() if p["id"] == pid), None)


def catalogue_brief(prices: dict[str, int] | None = None) -> str:
    """Compact one-line-per-package table for the system prompt."""
    # Kept short: prompt length dominates response time on small local models.
    # Departure dates are supplied per request by the matcher.
    lines = ["id | name | destination | N/D | type | ₹ per person twin | flights | visa | best season"]
    # `prices` overrides catalogue prices with live (demand-based / held) ones.
    for p in load_packages():
        if prices:
            p = {**p, "price": prices.get(p["id"], p["price"])}
        lines.append(
            f"{p['id']} | {p['name']} | {p['destination']} | {p['nights']}N/{p['days']}D | {p['trip_type']} | "
            f"{p['price']:,} | {p['flights']} | {p['visa']} | {p['best_season']}"
        )
    return "\n".join(lines)
