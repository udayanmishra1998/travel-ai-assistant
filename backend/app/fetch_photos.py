"""Download a small set of openly licensed destination photos from Wikimedia Commons.

    .venv/bin/python -m app.fetch_photos [--per-query 4]

Saves data/media/photos/<place>/<file>.jpg (1280 px wide, landscape only) and
data/media/photos/candidates.json with author, licence and source page for each photo.
Pick one per place into photos.json (what the app uses; credits are shown in the UI)
and delete the rest. Re-runnable: already-downloaded files are kept.
Only CC0, public-domain and CC BY / BY-SA files are accepted. No hotel photos:
our hotels are fictional, and a photo of a real hotel would misrepresent them.
Based on the travel-image-kit idea, trimmed to the places we sell.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
UA = "WanderlyHolidaysCaseStudy/1.0 (local demo app; python-urllib)"
OK_LIC = ("cc0", "public domain", "pd", "cc by", "cc-by")
BAD_TERMS = (" map", "map of", "logo", "flag", "coat of arms", "diagram", "locator", "stamp", "poster", "plan of", "drawing")
try:  # python.org builds on macOS ship without root certificates
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()
OUT = Path(__file__).resolve().parents[2] / "data" / "media" / "photos"

# place key -> searches. Keys are matched against package destinations and itinerary day titles.
PLACES: dict[str, list[str]] = {
    "zermatt": ["Matterhorn Zermatt"], "jungfraujoch": ["Jungfraujoch"], "lucerne": ["Lucerne Chapel Bridge"],
    "interlaken": ["Interlaken Lake Brienz"],
    "paris": ["Eiffel Tower Paris"], "rome": ["Colosseum Rome"], "venice": ["Venice Grand Canal"],
    "florence": ["Florence Duomo"], "santorini": ["Santorini Oia"], "athens": ["Acropolis Athens"],
    "dubai": ["Burj Khalifa Dubai skyline"], "dubai-marina": ["Dubai Marina"], "dubai-desert": ["Dubai desert dunes"],
    "abu-dhabi": ["Sheikh Zayed Grand Mosque Abu Dhabi exterior", "Sheikh Zayed Mosque"],
    "bali": ["Tanah Lot temple Bali"], "ubud": ["Tegalalang rice terrace"], "kintamani": ["Mount Batur Kintamani"],
    "seminyak": ["Seminyak beach Bali"],
    "phuket": ["Phuket beach"], "phi-phi": ["Phi Phi Islands"], "krabi": ["Railay beach Krabi"],
    "singapore": ["Marina Bay Sands Singapore"], "sentosa": ["Gardens by the Bay"],
    "kuala-lumpur": ["Petronas Towers"], "batu-caves": ["Batu Caves Murugan statue", "Batu Caves temple stairs"],
    "hanoi": ["Turtle Tower Hoan Kiem Lake", "Hanoi Old Quarter"], "ha-long": ["Ha Long Bay"], "da-nang": ["Hoi An ancient town"],
    "ho-chi-minh": ["Saigon Central Post Office", "Ho Chi Minh City skyline"],
    "munnar": ["Munnar tea plantation"], "thekkady": ["Periyar lake Thekkady"], "alleppey": ["Alleppey backwaters houseboat"],
    "kochi": ["Chinese fishing nets Fort Kochi"],
    "jaipur": ["Amber Fort Jaipur"], "jaipur-city": ["Hawa Mahal Jaipur"], "jodhpur": ["Mehrangarh Fort"],
    "udaipur": ["City Palace Udaipur Lake Pichola"],
    "havelock": ["Radhanagar beach Havelock"], "port-blair": ["Cellular Jail Port Blair"], "neil": ["Neil Island Andaman"],
}


def get(url: str, binary: bool = False):
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                d = r.read()
                return d if binary else json.loads(d)
        except Exception as e:
            print(f"  request failed ({e.__class__.__name__}: {e})", file=sys.stderr, flush=True)
            time.sleep(2 * (i + 1))
    return None


def clean(s: str | None) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60]


def search(q: str, n: int, width: int) -> list[tuple[str, dict]]:
    p = {"action": "query", "format": "json", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
         "gsrnamespace": 6, "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime",
         "iiurlwidth": width}
    d = get(API + "?" + urllib.parse.urlencode(p))
    pages = sorted(((d or {}).get("query", {}).get("pages", {}) or {}).values(), key=lambda pg: pg.get("index", 0))
    return [(pg["title"], pg["imageinfo"][0]) for pg in pages if pg.get("imageinfo")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-query", type=int, default=4)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--only", nargs="*", help="place keys to fetch")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    meta_path = OUT / "candidates.json"
    meta: dict[str, list[dict]] = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    seen = {p["title"] for ps in meta.values() for p in ps}
    for key, queries in PLACES.items():
        if a.only and key not in a.only:
            continue
        have = meta.setdefault(key, [])
        for q in queries:
            for title, ii in search(q, 30, a.width):
                if len(have) >= a.per_query:
                    break
                em = ii.get("extmetadata", {})
                lic = clean(em.get("LicenseShortName", {}).get("value")).lower()
                low = title.lower()
                if title in seen or not lic.startswith(OK_LIC) or any(t in low for t in BAD_TERMS):
                    continue
                if ii.get("mime") != "image/jpeg" or ii.get("width", 0) < 1200:
                    continue
                if ii["width"] < ii["height"] * 1.25:  # landscape only, it fills a card header
                    continue
                fn = OUT / key / (slug(title.replace("File:", "").rsplit(".", 1)[0]) + ".jpg")
                if not fn.exists():
                    b = get(ii.get("thumburl") or ii["url"], binary=True)
                    if not b:
                        continue
                    fn.parent.mkdir(parents=True, exist_ok=True)
                    fn.write_bytes(b)
                    time.sleep(0.4)
                have.append({
                    "file": f"photos/{key}/{fn.name}", "title": title, "query": q,
                    "author": clean(em.get("Artist", {}).get("value"))[:80] or "Unknown",
                    "license": clean(em.get("LicenseShortName", {}).get("value")),
                    "license_url": clean(em.get("LicenseUrl", {}).get("value")),
                    "source": ii.get("descriptionurl", ""),
                })
                seen.add(title)
        print(f"{key:14} {len(have)} photos", flush=True)
        meta_path.write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    total = sum(len(v) for v in meta.values())
    print(f"Done: {total} photos. Credits in {meta_path}")


if __name__ == "__main__":
    main()
