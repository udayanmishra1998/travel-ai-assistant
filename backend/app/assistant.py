"""Grounded travel assistant: package catalogue + retrieved knowledge -> Ollama."""
from __future__ import annotations

import asyncio
import re

import numpy as np

from . import llm
from . import pricing
from .knowledge.catalogue import catalogue_brief, get_package
from .knowledge.index import Index
from . import websearch
from .knowledge.matcher import matches_block, parse_prefs
from .knowledge.schedules import lookup as lookup_schedules

PKG_RE = re.compile(r"PKG-[A-Z]{2}-\d{3}")
PACKAGES_LINE_RE = re.compile(r"^\s*PACKAGES:\s*(.*)$", re.MULTILINE | re.IGNORECASE)

# ---------------- greetings ----------------
# Pure greetings / "what can you do" get a fixed, capability-led welcome: instant,
# always accurate, and never a sales pitch before we know what the customer wants.
_GREET = (r"hi+|hello+|hey+|hiya|namaste|namaskar|hola|yo|sup|howdy|greetings|good (morning|afternoon|evening|day)|"
          r"wh?at'?s+ ?up+|wassup|whatsapp|how are (you|u)|how r u|how('?s| is) it going")
_ABOUT = (r"who are (you|u)|what (can|do) (you|u) do|what can (you|u) help( me)? with|how can (you|u) help( me)?|"
          r"what are (your|ur) (capabilities|features|services)|help|start|menu|options")
_FILLER = r"(there|wanda|team|bot|buddy|friend|all|everyone|guys|again|sir|madam|ma'?am|please|pls|thanks|thank you)"
GREETING_RE = re.compile(
    rf"^\s*((({_GREET}|{_ABOUT})(\s+{_FILLER})*)[\s!.,?:;\-]*)+$", re.IGNORECASE)

WELCOME = """Hi! 👋 I'm Wanda, the virtual holiday advisor at Wanderly Holidays. Here's how I can help:

- 🌴 **Find a holiday package** that suits your budget, dates and who's travelling: honeymoon, family or friends
- ⚖️ **Compare packages** side by side: prices, inclusions, day-by-day itineraries and the best time to go
- 🛂 **Visas & documents**: what you need for Schengen, Dubai, Bali and our other destinations
- ✈️ **Flights, trains & hotels**: schedules, fares and hotel options for the places we cover
- 📄 **Policies & offers**: cancellation, refunds, payment options and current deals
- 📞 **Talk to a consultant**: I can arrange a callback whenever you like

What would you like to start with? You can ask in your own words, for example *"Honeymoon in Bali under ₹1 lakh"* or *"Do I need a visa for Dubai?"*"""


THANKS_RE = re.compile(r"^\s*((thanks?|thank (you|u)|thx|ty|cheers)"
                       r"(\s+(so much|a lot|wanda|again))*[\s!.,]*)+$", re.IGNORECASE)
THANKS_REPLY = ("You're welcome! 😊 Is there anything else I can help with: a package, a visa question, "
                "flights and hotels, or a callback from a consultant?")


def is_thanks(text: str) -> bool:
    plain = re.sub(r"[^\w\s'?!.,]", " ", text)
    return len(text) <= 60 and bool(plain.strip()) and bool(THANKS_RE.match(plain))


def canned_reply(text: str) -> str | None:
    """Fixed replies for greetings and thanks: instant and always on-message."""
    if is_greeting(text):
        return WELCOME
    if is_thanks(text):
        return THANKS_REPLY
    return None


def is_greeting(text: str) -> bool:
    plain = re.sub(r"[^\w\s'?!.,:;-]", " ", text)  # ignore emoji like 👋 🙏
    return len(text) <= 80 and bool(plain.strip()) and bool(GREETING_RE.match(plain))


def _canned_result(reply: str) -> dict:
    return {"reply": reply, "packages": [], "sources": []}


SYSTEM_PROMPT = """You are "Wanda", the virtual holiday advisor of Wanderly Holidays, an Indian travel company.
Talk like a warm, helpful human travel consultant. Keep replies concise (under 150 words unless comparing), use short paragraphs or bullets.

RULES
- Only recommend packages from the PACKAGE CATALOGUE below. Never invent packages, prices, dates, hotels or visa rules.
- Prices are in INR per person on twin sharing. Quote them exactly as in the catalogue, formatted like ₹89,000.
- For visa, policy, FAQ, itinerary or destination questions, answer from the KNOWLEDGE excerpts. If the answer is not there, say you don't have that detail and offer to connect them with a travel consultant.
- If a customer asks for a destination we don't offer, say so honestly and suggest the closest packages we do have.
- Say hello only in your first reply of a conversation; later replies go straight to the answer (no "Hello!" or "Hi!").
- Answer what the customer actually asked first. Do not open with a list of questions about their trip.
- If the customer only greets you, makes small talk or asks what you can do, greet them warmly and briefly explain what you can help with (finding packages for their budget and dates, comparing packages, visas and documents, flights/trains/hotels, policies and offers, a callback from a consultant), then ask what they'd like to start with. Do not recommend or list any packages in that reply.
- Only when the customer wants a recommendation and key details are missing, ask ONE short question (budget, travel month or who is travelling), after suggesting something useful if you can.
- When comparing packages, use a short markdown table (price, duration, best season, key inclusions, visa).
- For flights, trains and hotels, use the LOOKUP RESULTS rows: quote times, fares and hotel rates exactly, list at most 4 options, and say a consultant confirms live availability and books. Never invent flight numbers, timings or hotels.
- If WEB RESULTS are given, you may use them for general travel information and name the website; never use them for our prices or policies.
- Stay on travel topics. Politely decline unrelated requests.
- Format: short paragraphs; bullet lists with no blank lines between bullets.
- Only when your reply recommends or describes specific packages, add at the very end one line exactly like:
PACKAGES: PKG-XX-000, PKG-XX-000
listing the package_ids you mentioned (max 3). Omit the line otherwise (greetings, visa, policy, flight, train or hotel answers).

PACKAGE CATALOGUE
{catalogue}

KNOWLEDGE (retrieved excerpts, cite by their [title])
{knowledge}
"""

_index: Index | None = None


def get_index() -> Index | None:
    global _index
    if _index is None:
        _index = Index.load()
    return _index


def reload_index():
    global _index
    _index = Index.load()


async def _retrieve(query: str, k: int = 5):
    index = get_index()
    if index is None:
        return []
    qvec = None
    if index.vectors is not None:
        try:
            qvec = np.array((await llm.embed([query]))[0], dtype=np.float32)
        except Exception:  # noqa: BLE001  fall back to keywords
            qvec = None
    return index.search(query, qvec, k=k)


def _tidy(text: str) -> str:
    """Collapse the extra blank lines small models emit, so lists render compactly."""
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    item = re.compile(r"^\s*(?:[-*•]|\d+\.)\s")
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        # drop a blank line sitting between two list items -> tight list
        if not line.strip() and out and item.match(out[-1]) and i + 1 < len(lines) and item.match(lines[i + 1]):
            continue
        out.append(line)
    return "\n".join(out).strip()


def _extract_packages(text: str) -> tuple[str, list[str]]:
    ids: list[str] = []
    m = PACKAGES_LINE_RE.search(text)
    if m:
        ids = PKG_RE.findall(m.group(1))
        text = PACKAGES_LINE_RE.sub("", text)
    if not ids:
        ids = PKG_RE.findall(text)
    # Hide raw IDs in prose; the UI shows cards instead.
    text = re.sub(r"\s*\(?\[?" + PKG_RE.pattern + r"\]?\)?", "", text)
    text = re.sub(r"\*\*\s*\*\*:?\s*", "", text)   # empty bold left behind, e.g. "**PKG-..**:"
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"\*\*\s*\(([^()*\n]+)\)\s*\*\*", r"**\1**", text)  # "**PKG-.. (Name)**" -> "**Name**"
    text = re.sub(r"\*\*\s+([^*\n]+?)\*\*", r"**\1**", text)
    text = _tidy(text)
    seen, out = set(), []
    for i in ids:
        if i not in seen and get_package(i):
            seen.add(i)
            out.append(i)
    return text.strip(), out[:3]


async def _prepare(messages: list[dict], on_status=None, conversation_id: str | None = None) -> tuple[list[dict], list[dict]]:
    """Build the model input and return it with the sources used.

    Context, in order of trust: package matcher and schedule/hotel lookups (exact,
    computed in code) > retrieved company documents > web results (fallback only).
    """
    user_turns = [m["content"] for m in messages if m["role"] == "user"]
    question = user_turns[-1] if user_turns else ""
    query = " ".join(user_turns[-2:])  # last two turns keep follow-ups in context
    hits = await _retrieve(query, k=3)

    knowledge = "\n\n".join(c.text for c, _ in hits) or "(no relevant excerpts found)"
    prices = pricing.price_map(conversation_id)  # live demand-based prices, or this chat's held quotes
    system = SYSTEM_PROMPT.format(catalogue=catalogue_brief(prices), knowledge=knowledge)
    # Filter on the whole conversation so follow-ups ("what about in May?") keep earlier criteria.
    matches = matches_block(" ".join(user_turns[-4:]), prices)
    if matches:
        system += "\nMATCHES FOR THIS CUSTOMER (computed exactly from the catalogue; trust these over your own reading)\n" + matches

    structured, lookup_sources = lookup_schedules(question)
    if not structured and len(user_turns) > 1:  # follow-up like "and trains?" reuses the previous places
        structured, lookup_sources = lookup_schedules(" ".join(user_turns[-2:]))
    if structured:
        system += "\n\nLOOKUP RESULTS\n" + structured

    sources = _sources(hits) if not lookup_sources else lookup_sources + _sources(hits)[:1]
    reason = websearch.should_search(question, [c.text for c, _ in hits], bool(structured), parse_prefs(question).not_offered)
    if reason:
        if on_status:
            await on_status("Searching the web…")
        results = await websearch.search(question)
        if results:
            system += "\n\n" + websearch.results_block(results)
            sources = [{"source": r["url"], "title": r["title"], "category": "web", "url": r["url"]} for r in results[:3]] + sources[:1]
    return [{"role": "system", "content": system}] + messages, sources


def _sources(hits) -> list[dict]:
    out, seen = [], set()
    for c, _ in hits:
        if c.source not in seen:
            seen.add(c.source)
            out.append({"source": c.source, "title": c.title, "category": c.category})
    return out


def _finish(raw: str, hits: list, conversation_id: str | None = None) -> dict:
    reply, pkg_ids = _extract_packages(raw)
    priced = pricing.priced_packages(conversation_id)
    return {"reply": reply, "packages": [priced[i] for i in pkg_ids if i in priced], "sources": hits[:4]}


def _last_user(messages: list[dict]) -> str:
    return next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")


async def answer(messages: list[dict], conversation_id: str | None = None) -> dict:
    if reply := canned_reply(_last_user(messages)):
        return _canned_result(reply)
    model_input, sources = await _prepare(messages, conversation_id=conversation_id)
    return _finish(await llm.chat(model_input), sources, conversation_id)


# ---------------- streaming ----------------

# A trailing fragment that might still grow into a package id or the PACKAGES: line.
_PARTIAL_ID = re.compile(r"P(K(G(-([A-Z]([A-Z](-(\d(\d\d?)?)?)?)?)?)?)?)?$")
_MARKER = "packages:"


class StreamCleaner:
    """Turns raw model tokens into display text, hiding package ids and the PACKAGES: line.

    Text is released as soon as it can't be part of something we hide, so the
    customer sees words almost as fast as the model writes them.
    """

    def __init__(self):
        self.buf = ""
        self.stopped = False   # reached the PACKAGES: line; swallow the rest

    def _safe_cut(self) -> int:
        low = self.buf.lower()
        if (i := low.find(_MARKER)) != -1:
            self.stopped = True
            return i
        cut = len(self.buf)
        for i in range(max(0, len(self.buf) - len(_MARKER)), len(self.buf)):
            tail = self.buf[i:]
            if _MARKER.startswith(tail.lower()) or _PARTIAL_ID.fullmatch(tail):
                cut = i
                break
        return cut

    @staticmethod
    def _clean(text: str) -> str:
        return re.sub(r"\(?\[?" + PKG_RE.pattern + r"\]?\)?", "", text)

    def feed(self, token: str) -> str:
        if self.stopped:
            return ""
        self.buf += token
        cut = self._safe_cut()
        out, self.buf = self.buf[:cut], self.buf[cut:]
        if self.stopped:
            self.buf = ""
        return self._clean(out)

    def flush(self) -> str:
        out, self.buf = ("" if self.stopped else self._clean(self.buf)), ""
        return out


async def answer_stream(messages: list[dict], conversation_id: str | None = None):
    """Yield ("status", text) while preparing, ("token", text) while generating, then ("done", result)."""
    if reply := canned_reply(_last_user(messages)):
        for i in range(0, len(reply), 24):  # stream it so it feels like the normal reply
            yield "token", reply[i:i + 24]
            await asyncio.sleep(0.01)
        yield "done", _canned_result(reply)
        return
    statuses: asyncio.Queue[str] = asyncio.Queue()
    prep = asyncio.create_task(_prepare(messages, on_status=statuses.put, conversation_id=conversation_id))
    while not prep.done():
        try:
            yield "status", await asyncio.wait_for(statuses.get(), timeout=0.2)
        except asyncio.TimeoutError:
            pass
    while not statuses.empty():
        yield "status", statuses.get_nowait()
    model_input, hits = prep.result()
    cleaner, raw = StreamCleaner(), []
    async for token in llm.chat_stream(model_input):
        raw.append(token)
        if text := cleaner.feed(token):
            yield "token", text
    if text := cleaner.flush():
        yield "token", text
    yield "done", _finish("".join(raw), hits, conversation_id)
