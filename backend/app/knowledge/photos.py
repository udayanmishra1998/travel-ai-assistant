"""Curated destination photos (Wikimedia Commons, open licences) for package, comparison and itinerary cards.

data/media/photos/photos.json holds one chosen photo per place with author, licence and source,
so every photo can be credited in the UI. Downloaded with `python -m app.fetch_photos`.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from ..config import get_settings

# Text that maps to a place photo, most specific first ("Burj Khalifa" before "Dubai").
MATCHERS: list[tuple[str, tuple[str, ...]]] = [
    ("jungfraujoch", ("jungfrau",)), ("zermatt", ("zermatt", "matterhorn")),
    ("lucerne", ("lucerne", "luzern", "titlis", "zurich")), ("interlaken", ("interlaken", "golden pass", "paragliding")),
    ("paris", ("paris", "versailles", "eiffel")), ("venice", ("venice", "murano")), ("florence", ("florence",)),
    ("rome", ("rome", "vatican", "colosseum")), ("santorini", ("santorini", "catamaran")), ("athens", ("athens", "acropolis")),
    ("dubai-desert", ("desert", "safari", "dune")), ("dubai-marina", ("marina", "dhow", "theme park")),
    ("abu-dhabi", ("abu dhabi",)), ("dubai", ("dubai", "burj khalifa")),
    ("kintamani", ("kintamani", "batur")), ("ubud", ("ubud", "rice terrace")),
    ("seminyak", ("seminyak", "uluwatu", "nusa", "candle-light", "beach day")), ("bali", ("bali", "tanah lot")),
    ("phi-phi", ("phi phi",)), ("krabi", ("krabi",)), ("phuket", ("phuket",)),
    ("sentosa", ("gardens by the bay", "night safari", "sentosa")), ("singapore", ("singapore",)),
    ("batu-caves", ("batu",)), ("kuala-lumpur", ("kuala lumpur", "kl ")),
    ("ha-long", ("ha long", "halong")), ("da-nang", ("hoi an", "da nang", "ba na", "golden bridge")),
    ("ho-chi-minh", ("ho chi minh", "saigon", "cu chi")), ("hanoi", ("hanoi",)),
    ("alleppey", ("alleppey", "backwater", "houseboat", "kumarakom")), ("thekkady", ("thekkady", "periyar")),
    ("munnar", ("munnar",)), ("kochi", ("kochi", "cochin")),
    ("jaipur-city", ("jaipur sightseeing", "hawa mahal", "pink city")), ("jodhpur", ("jodhpur",)), ("udaipur", ("udaipur",)), ("jaipur", ("jaipur", "amber")),
    ("neil", ("neil island",)), ("havelock", ("havelock", "elephant beach", "radhanagar")),
    ("port-blair", ("port blair", "cellular jail")),
]

# Places each package may show, so "desert" in Jaisalmer never shows Dubai's dunes.
PACKAGE_PLACES = {
    "PKG-EU-001": {"lucerne", "interlaken", "jungfraujoch", "zermatt"},
    "PKG-EU-002": {"paris", "lucerne", "venice", "florence", "rome"},
    "PKG-EU-003": {"athens", "santorini"},
    "PKG-ME-004": {"dubai", "dubai-marina", "dubai-desert"},
    "PKG-ME-005": {"dubai", "dubai-marina", "dubai-desert", "abu-dhabi"},
    "PKG-SA-006": {"bali", "ubud", "kintamani", "seminyak"},
    "PKG-SA-007": {"phuket", "phi-phi", "krabi"},
    "PKG-SA-008": {"singapore", "sentosa", "kuala-lumpur", "batu-caves"},
    "PKG-SA-009": {"hanoi", "ha-long", "da-nang", "ho-chi-minh"},
    "PKG-IN-010": {"kochi", "munnar", "thekkady", "alleppey"},
    "PKG-IN-011": {"jaipur", "jaipur-city", "jodhpur", "udaipur"},
    "PKG-IN-012": {"port-blair", "havelock", "neil"},
}

PACKAGE_HERO = {
    "PKG-EU-001": "zermatt", "PKG-EU-002": "paris", "PKG-EU-003": "santorini", "PKG-ME-004": "dubai",
    "PKG-ME-005": "abu-dhabi", "PKG-SA-006": "bali", "PKG-SA-007": "phi-phi", "PKG-SA-008": "singapore",
    "PKG-SA-009": "ha-long", "PKG-IN-010": "alleppey", "PKG-IN-011": "udaipur", "PKG-IN-012": "havelock",
}


@lru_cache
def _photos() -> dict[str, dict]:
    path = get_settings().data_dir / "media" / "photos" / "photos.json"
    if not path.exists():
        return {}
    out = {}
    for key, p in json.loads(path.read_text()).items():
        author = re.sub(r"\s+", " ", p.get("author") or "Unknown").strip()
        out[key] = {"url": f"/api/media/{p['file']}", "author": author[:60], "license": p.get("license", ""),
                    "source": p.get("source", "")}
    return out


def photo(key: str | None) -> dict | None:
    return _photos().get(key) if key else None


def photo_for(text: str, allowed: set[str] | None = None) -> dict | None:
    """Photo of the place named last in the text: "Ubud to Seminyak" shows Seminyak, where the day ends.
    Ties (same position) go to the more specific matcher, listed first."""
    t = f" {text.lower()} "
    best, best_pos = None, -1
    for key, words in MATCHERS:
        if allowed is not None and key not in allowed:
            continue
        pos = max((t.rfind(w) for w in words), default=-1)
        if pos > best_pos:
            best, best_pos = key, pos
    return photo(best)


def package_photo(package_id: str) -> dict | None:
    return photo(PACKAGE_HERO.get(package_id))
