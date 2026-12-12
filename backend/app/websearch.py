"""Free web search fallback (DuckDuckGo via the `ddgs` package, no API key).

Used only when our own data can't answer a general travel question, or the
customer asks for something current (weather, news, "latest" rules).
Only the customer's question text is sent, with phone numbers and emails removed.
"""
from __future__ import annotations

import asyncio
import logging
import re

from .config import get_settings
from .knowledge.index import tokenize
from .tagging import classify_intent

log = logging.getLogger(__name__)

FRESH_RE = re.compile(
    r"\b(latest|current(ly)?|today|tonight|this (week|month|year)|right now|now|news|live|real[- ]?time|recent(ly)?|"
    r"updated?|2026|2027|weather|forecast|open (now|today)|strike|closed|protest|advisory|events?|festival)\b",
    re.I,
)
# Intents about our own products/policies: never answered from the web.
OWN_DATA_INTENTS = {"price_offers", "booking_intent", "policy", "complaint", "human_handover", "comparison"}
PII_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s-]{7,}\d")



def clean_title(title: str) -> str:
    """Some engines return several page titles run together ("A | SiteB title | Site..."): keep the first, max 90 chars."""
    t = re.split(r"\s+[|–—]\s+", (title or "").strip())[0].strip()
    return t if len(t) <= 90 else t[:87].rsplit(" ", 1)[0] + "…"

def coverage(query: str, texts: list[str]) -> float:
    """Share of the query's meaningful words found in the retrieved text."""
    q = set(tokenize(query))
    if not q:
        return 1.0
    have = set()
    for t in texts:
        have |= set(tokenize(t))
    return len(q & have) / len(q)


def should_search(question: str, retrieved: list[str], has_structured: bool, not_offered: list[str]) -> str | None:
    """Return a reason to search the web, or None."""
    s = get_settings()
    if not s.web_search_enabled:
        return None
    intent = classify_intent(question)
    if intent in OWN_DATA_INTENTS:
        return None
    if FRESH_RE.search(question):
        return "fresh_info"
    if has_structured:
        return None
    if not_offered and intent in ("destination_info", "visa", "flights_transport", "flights", "trains", "hotels", "itinerary", "general", "recommendation"):
        return "destination_not_in_our_data"
    if intent in ("destination_info", "visa", "flights_transport", "itinerary", "general") and coverage(question, retrieved) < 0.5:
        return "weak_local_match"
    return None


def _clean_query(q: str) -> str:
    q = PII_RE.sub(" ", q)
    q = re.sub(r"\s+", " ", q).strip()
    return (q[:200] + " travel") if "travel" not in q.lower() else q[:200]


def _search_sync(query: str, n: int, region: str, backends: list[str]) -> list[dict]:
    """Try each engine in turn (free engines rate-limit unpredictably); keep only real http(s) links."""
    from ddgs import DDGS  # imported lazily so the app runs without it

    for backend in backends:
        try:
            raw = DDGS().text(query, region=region, safesearch="moderate", max_results=n + 2, backend=backend)
        except Exception as e:  # noqa: BLE001
            log.info("web search via %s failed: %s", backend, e)
            continue
        results = [
            {"title": clean_title(r.get("title", "")), "url": r["href"], "snippet": (r.get("body") or "")[:400]}
            for r in raw
            if str(r.get("href", "")).startswith(("http://", "https://"))
        ][:n]
        if results:
            log.info("web search via %s: %d results", backend, len(results))
            return results
    return []


async def _tavily(query: str, n: int) -> list[dict]:
    import httpx

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            "https://api.tavily.com/search",
            json={"query": query, "max_results": n, "search_depth": "basic"},
            headers={"Authorization": f"Bearer {get_settings().tavily_api_key}"},
        )
        r.raise_for_status()
        return [
            {"title": clean_title(x.get("title", "")), "url": x["url"], "snippet": (x.get("content") or "")[:400]}
            for x in r.json().get("results", [])
            if str(x.get("url", "")).startswith(("http://", "https://"))
        ]


async def search(question: str, timeout: float = 15.0) -> list[dict]:
    s = get_settings()
    if s.tavily_api_key:
        try:
            if results := await _tavily(_clean_query(question), s.web_search_max_results):
                return results
        except Exception as e:  # noqa: BLE001
            log.warning("Tavily search failed, falling back to free engines: %s", e)
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_search_sync, _clean_query(question), s.web_search_max_results, s.web_search_region,
                              [b.strip() for b in s.web_search_backends.split(",") if b.strip()]),
            timeout,
        )
    except Exception as e:  # noqa: BLE001  web is best-effort
        log.warning("web search failed: %s", e)
        return []


def results_block(results: list[dict]) -> str:
    lines = [f"[{i}] {r['title']} ({r['url']})\n{r['snippet']}" for i, r in enumerate(results, 1)]
    return (
        "WEB RESULTS (from the internet, not our company data). Use them only for general travel information; "
        "never for our package prices, policies or availability. Mention the source site naturally, e.g. "
        "'according to <site>', and remind the customer to double-check time-sensitive details.\n" + "\n\n".join(lines)
    )
