"""Structured results for comparison tables, itinerary timelines and visa checklists.

Built from our own files in code (not from the model's text), so the cards can't
show an invented price, day or document.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache

from ..config import get_settings
from .catalogue import load_packages
from .photos import PACKAGE_PLACES, photo_for

# ---------------- visa ----------------

# visa_requirements.csv "Destination" -> words customers use for it
VISA_KEYWORDS = {
    "Schengen": ["schengen", "europe", "switzerland", "swiss", "france", "paris", "italy", "rome", "venice", "greece",
                 "santorini", "athens", "zurich", "lucerne", "interlaken", "zermatt"],
    "United Arab Emirates": ["uae", "dubai", "abu dhabi", "emirates"],
    "Indonesia": ["indonesia", "bali", "ubud", "seminyak"],
    "Thailand": ["thailand", "phuket", "krabi", "bangkok"],
    "Singapore": ["singapore"],
    "Malaysia": ["malaysia", "kuala lumpur"],
    "Vietnam": ["vietnam", "hanoi", "ho chi minh", "saigon", "ha long", "halong", "da nang"],
    "India": ["kerala", "rajasthan", "andaman", "munnar", "alleppey", "kochi", "jaipur", "udaipur", "jodhpur",
              "port blair", "havelock", "domestic"],
}


@lru_cache
def _visa_rows() -> list[dict]:
    path = get_settings().data_dir / "visa" / "visa_requirements.csv"
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _visa_key(destination: str) -> str | None:
    return next((k for k in VISA_KEYWORDS if destination.startswith(k)), None)


def visa_cards(text: str) -> list[dict]:
    """Visa checklist cards for the destinations mentioned in `text` (max 2)."""
    t = text.lower()
    cards = []
    for row in _visa_rows():
        key = _visa_key(row["Destination"])
        if not key or not any(re.search(rf"\b{re.escape(w)}\b", t) for w in VISA_KEYWORDS[key]):
            continue
        words = VISA_KEYWORDS[key]
        pkgs = [p for p in load_packages()
                if any(w in f"{p['destination']} {p['countries']} {p['region']}".lower() for w in words)]
        sep = r";\s*" if ";" in row["Documents"] else r",\s*(?![^()]*\))"  # commas inside (...) aren't separators
        docs = [d.strip().rstrip(".") for d in re.split(sep, row["Documents"]) if d.strip()]
        docs = [d[0].upper() + d[1:] for d in docs]
        cards.append({
            "id": key,
            "destination": row["Destination"],
            "requirement": row["Requirement for Indian passport holders"],
            "documents": docs,
            "fees": row["Fees"],
            "processing_time": row["Processing time"],
            "notes": row["Notes"],
            "packages": [{"id": p["id"], "name": p["name"], "visa": p["visa"]} for p in pkgs],
        })
    return cards[:2]


# ---------------- itinerary ----------------

@lru_cache
def itinerary(package_id: str) -> dict | None:
    """Day-by-day plan parsed from data/itineraries/<id>_*.docx."""
    import docx  # python-docx

    folder = get_settings().data_dir / "itineraries"
    path = next(folder.glob(f"{package_id}_*.docx"), None)
    if not path:
        return None
    days, hotels, section = [], [], None
    for para in docx.Document(path).paragraphs:
        text, style = para.text.strip(), para.style.name
        if not text or text.startswith("SAMPLE DATA"):
            continue
        if style.startswith("Heading"):
            m = re.match(r"Day\s+(\d+)\s*[:\-–]\s*(.*)", text, re.I)
            if m:
                days.append({"day": int(m.group(1)), "title": m.group(2).strip(), "details": []})
                section = "day"
            else:
                section = "hotels" if "hotel" in text.lower() else None
        elif section == "day" and days:
            days[-1]["details"].append(text)
        elif section == "hotels" and "Bullet" in style:
            hotels.append(text)
    if not days:
        return None
    return {"days": [{**d, "details": " ".join(d["details"])} for d in days], "hotels": hotels}


def _day_photos(days: list[dict], hero: dict | None, allowed: set[str] | None = None) -> list[dict]:
    """A photo per day where the title names a place; skipped if it repeats the hero or the previous day."""
    out, prev = [], hero
    for d in days:
        p = photo_for(d["title"], allowed) or photo_for(d.get("details", ""), allowed)
        if p and (p == prev or p == hero):
            p = None
        out.append({**d, "photo": p})
        prev = p or prev
    return out


def itinerary_card(pkg: dict) -> dict | None:
    it = itinerary(pkg["id"])
    if not it:
        return None
    return {
        "id": pkg["id"], "name": pkg["name"], "destination": pkg["destination"],
        "nights": pkg["nights"], "days_count": pkg["days"], "price": pkg["price"],
        "image": pkg["image"], "photo": pkg.get("photo"), "hotels": it["hotels"],
        "days": _day_photos(it["days"], pkg.get("photo"), PACKAGE_PLACES.get(pkg["id"])),
        "departures": pkg["departures"][:4],
    }


# ---------------- comparison ----------------

def compare_card(pkgs: list[dict]) -> dict:
    """Side-by-side rows for 2-3 (already priced) packages."""
    return {
        "packages": [{
            "id": p["id"], "name": p["name"], "destination": p["destination"], "image": p["image"], "photo": p.get("photo"),
            "price": p["price"], "base_price": p.get("base_price", p["price"]),
            "duration": f"{p['nights']}N / {p['days']}D", "trip_type": p["trip_type"],
            "best_season": p["best_season"], "flights": p["flights"], "visa": p["visa"],
            "hotels": p["hotels"][:3], "inclusions": p["inclusions"][:5], "departures": p["departures"][:3],
            "held_until": p.get("held_until"),
        } for p in pkgs[:3]],
    }
