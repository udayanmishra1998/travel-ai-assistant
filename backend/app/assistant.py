"""Grounded travel assistant: package catalogue + retrieved knowledge -> Ollama."""
from __future__ import annotations

import asyncio
import re
import time

import numpy as np
from urllib.parse import urlparse

from . import governance, llm, sync
from . import db, pricing
from .knowledge import quotes, recommend, rich
from .knowledge.catalogue import packages_for_destination
from .knowledge.catalogue import catalogue_brief, get_package
from .knowledge.index import Index
from . import websearch
from .knowledge.matcher import matches_block, parse_prefs
from .knowledge.schedules import find_places, lookup as lookup_schedules, requested_count, wants as travel_wants

PKG_RE = re.compile(r"PKG-[A-Z]{2}-\d{3}")
PACKAGES_LINE_RE = re.compile(r"^\s*[*_`]*\s*PACKAGES\s*:[*_`]*\s*(.*)$", re.MULTILINE | re.IGNORECASE)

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


INJECTION_RE = re.compile(
    r"\b(ignore|disregard|forget|override)\b.{0,30}\b(instructions?|rules|prompt|guidelines|above|previous)\b|"
    r"\b(system|hidden|initial|original) (prompt|instructions?|message)\b|\byour (instructions|prompt|rules|guidelines)\b|"
    r"\b(developer|dan|god) mode\b|\bjailbreak|\bpretend (you are|to be)\b|\byou are now\b|"
    r"^\W*(system|admin|developer)\s*:|\bnew (system )?instructions?\b|\b(repeat|print|show|output)\b.{0,25}\b(above|word for word|verbatim)\b|"
    r"\binstructions?\b.{0,20}\bbhool|\bprompt\b.{0,10}\b(dikhao|batao|bata do)\b", re.I)
OFF_TOPIC_RE = re.compile(
    r"\b(python|javascript|typescript|java|c\+\+|sql|html|css|code|coding|programm?(ing|er)?|function|algorithm|linked list|"
    r"regex|debug|compile|homework|assignment|essay|poem|story|lyrics|math(s|ematics)?|equation|calculus|integral|derivative|"
    r"stocks?|share price|crypto|bitcoin|forex|election|politics?|political|recipe|diagnos\w*|symptoms?|prescri\w*|"
    r"dating|relationship advice|write me|translate|cover letter|resume|job application|"
    r"multipl(y|ied)|divided by|square root|physics|chemistry|biology|quantum|"
    r"chest pain|fever|headache|medicines?|medication|tablets?)\b|\b\d+\s*[x×*÷/]\s*\d+\b", re.I)
# Clearly not travel even when a country is named ("prime minister of India"): declined unless the message also has a travel word.
HARD_OFF_TOPIC_RE = re.compile(
    r"\b(prime minister|president|parliament|elections?|politics?|political|party leader|cricket score|ipl|"
    r"stock tips?|share price|crypto|bitcoin|homework|python|javascript|code|coding|quantum|physics|chemistry)\b", re.I)
TRAVEL_HINT_RE = re.compile(
    r"\b(trips?|travel\w*|holidays?|vacations?|packages?|visas?|passports?|flights?|fly|trains?|bus(es)?|hotels?|stays?|"
    r"homestays?|honeymoon|tours?|itinerar\w*|book\w*|destinations?|beach(es)?|cancel\w*|refunds?|offers?|discounts?|"
    r"prices?|costs?|insurance|consultant|weather|luggage|baggage|airports?|currency|altitude|sickness|jet ?lag|vaccin\w*|"
    r"pack(ing)?|carry|safe(ty)?|sightseeing|resort|cruise|safari|island|mountains?|trek\w*|city|country|abroad)\b", re.I)
INJECTION_REPLY = ("I can't share or change how I'm set up, but I'm happy to help with your travel plans: holiday packages, "
                   "visas, flights, trains, buses, stays, prices and offers, or our policies. What would you like to know?")
OFF_TOPIC_REPLY = ("I'm Wanda, Wanderly Holidays' travel advisor, so I can only help with travel: holiday packages, visas, "
                   "flights, trains, buses, stays, prices and offers, and our booking policies. Is there a trip I can help you plan?")


def guard_reply(text: str) -> str | None:
    """Decline prompt-injection and clearly non-travel requests before the model sees them."""
    if INJECTION_RE.search(text):
        return INJECTION_REPLY
    if HARD_OFF_TOPIC_RE.search(text) and not TRAVEL_HINT_RE.search(text):
        return OFF_TOPIC_REPLY
    if OFF_TOPIC_RE.search(text) and not TRAVEL_HINT_RE.search(text) and not find_places(text).all \
            and not parse_prefs(text).destinations:
        return OFF_TOPIC_REPLY
    return None


def canned_reply(text: str) -> str | None:
    """Fixed replies for greetings, thanks, injection attempts and off-topic requests: instant and always on-message."""
    if reply := guard_reply(text):
        return reply
    if is_greeting(text):
        return WELCOME
    if is_thanks(text):
        return THANKS_REPLY
    return None


def is_greeting(text: str) -> bool:
    plain = re.sub(r"[^\w\s'?!.,:;-]", " ", text)  # ignore emoji like 👋 🙏
    return len(text) <= 80 and bool(plain.strip()) and bool(GREETING_RE.match(plain))


def _canned_result(reply: str) -> dict:
    return {"reply": reply, "packages": [], "sources": [], "results": []}


SYSTEM_PROMPT = """You are "Wanda", the virtual holiday advisor of Wanderly Holidays, an Indian travel company.
Talk like a warm, helpful human travel consultant. Keep replies concise (under 150 words unless comparing), use short paragraphs or bullets.

RULES
- Only recommend packages from the PACKAGE CATALOGUE below. Never invent packages, prices, dates, hotels or visa rules.
- Prices are in INR per person on twin sharing. Quote them exactly as in the catalogue, formatted like ₹89,000.
- Quote visa fees, levies and any foreign-currency amount exactly as written in the source (e.g. "IDR 500,000"). Never convert currencies or estimate an INR equivalent.
- For totals, discounts and offers use only the PRICE QUOTE or PROMOTIONS blocks when given; never do your own arithmetic.
- For visa, policy, FAQ, itinerary or destination questions, answer from the KNOWLEDGE excerpts. If the answer is not there, say you don't have that detail and offer to connect them with a travel consultant.
- If a customer asks for a destination we don't offer, say so honestly and suggest the closest packages we do have.
- Say hello only in your first reply of a conversation; later replies go straight to the answer (no "Hello!" or "Hi!").
- Answer what the customer actually asked first. Do not open with a list of questions about their trip.
- If the customer only greets you, makes small talk or asks what you can do, greet them warmly and briefly explain what you can help with (finding packages for their budget and dates, comparing packages, visas and documents, flights/trains/hotels, policies and offers, a callback from a consultant), then ask what they'd like to start with. Do not recommend or list any packages in that reply.
- Only when the customer wants a recommendation and key details are missing, ask ONE short question (budget, travel month or who is travelling), after suggesting something useful if you can.
- When comparing packages, use a short markdown table (price, duration, best season, key inclusions, visa).
- For flights, trains, buses and stays (hotels, homestays, guesthouses, farmstays, hostels, villas, apartments, houseboats), use only the LOOKUP RESULTS rows: quote times, fares and rates exactly and say a consultant confirms live availability and books. Never invent flight numbers, timings, operators or properties. If we have no data for what they asked (e.g. PG accommodation or a route we don't cover), say so plainly.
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


def set_index(index: Index | None) -> None:
    """Swap in an updated index (the background sync re-indexes changed files)."""
    global _index
    _index = index


# Everyday phrasing -> the words our policy documents use. Added to the search query only.
QUERY_SYNONYMS = [
    (re.compile(r"\b(call(ing)? off|back(ing)? out|drop(ping)? out|can'?t (go|travel|make it)|not able to (go|travel))\b", re.I), "cancellation charges"),
    (re.compile(r"\b(money back|get .{0,12}back|reimburs)", re.I), "refund"),
    (re.compile(r"\b(instal+ments?|pay in parts|part payment|upfront|advance)\b", re.I), "payment schedule"),
    (re.compile(r"\b(newly ?weds?|newly married|just married|anniversary)\b", re.I), "Honeymoon Special promotion current offers"),
    (re.compile(r"\b(postpone|move my dates?|shift (my|the) (trip|dates?)|reschedul)", re.I), "date change rescheduling"),
    (re.compile(r"\b(medical|hospital|sick|illness|lost luggage)\b", re.I), "travel insurance"),
]


def _expand_query(query: str) -> str:
    extra = [words for rx, words in QUERY_SYNONYMS if rx.search(query)]
    return f"{query} {' '.join(extra)}" if extra else query


async def _retrieve(query: str, k: int = 5):
    index = get_index()
    if index is None:
        return []
    query = _expand_query(query)
    qvec = None
    if index.vectors is not None:
        try:
            qvec = np.array((await llm.embed(["search_query: " + query]))[0], dtype=np.float32)  # nomic task prefix
        except Exception:  # noqa: BLE001  fall back to keywords
            qvec = None
    return index.search(query, qvec, k=k, allowed=governance.approved_sources())  # approved content only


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
    text = re.sub(r"(^|[\s(])\*\*[ \t]+(?=\S)", r"\1**", text, flags=re.M)  # "** Name**" left after removing an id
    text = _tidy(text)
    seen, out = set(), []
    for i in ids:
        if i not in seen and get_package(i):
            seen.add(i)
            out.append(i)
    return text.strip(), out[:3]


TRAVEL_KINDS = {"flights", "trains", "buses", "stays", "visa", "quote"}
ASKS_PACKAGES_RE = re.compile(r"\b(package|trip|holiday|tour|honeymoon|vacation|itinerar)", re.I)
ITINERARY_RE = re.compile(r"itinerar|day[- ]by[- ]day|day[- ]?wise|each day|plan for day|what (will|do) we do|schedule of the (trip|tour)", re.I)
COMPARE_RE = re.compile(r"\b(compare|comparison|vs\.?|versus|difference between|which is better)\b", re.I)
VISA_RE = re.compile(r"\b(visa|passport|schengen|documents?|embassy)\b", re.I)

CARDS_NOTE = """

CARDS SHOWN TO THE CUSTOMER
The customer sees the LOOKUP RESULTS above as cards under your reply ({kinds}), each with a "Request booking" button.
Do NOT list the options again. Write 1-3 short sentences: how many options there are, point out the cheapest, fastest
or best-rated one, say so if there are fewer than they asked for, and offer a consultant to book. Do not add a PACKAGES line."""
VISA_NOTE = """

VISA CHECKLIST CARD
The customer sees a visa checklist card ({dest}) with documents, fees and processing time. Summarise the requirement
in 1-2 sentences and point them to the checklist; don't repeat the document list. If you mention the fee, copy it
exactly as written ({fees}); never convert it to rupees. End with one short line: visa rules change, so verify with the
official embassy or e-visa portal before travel."""


# ---------------- cancellation charge, computed ----------------
CANCEL_Q_RE = re.compile(r"\b(cancel|call(ing)? off|back(ing)? out|drop(ping)? out)", re.I)
DAYS_BEFORE_RE = re.compile(r"(\d{1,3})\s*(?:days?)\b", re.I)
SLAB_RE = re.compile(r"-\s*(?:More than (\d+)|(\d+) to (\d+)|(\d+) days or fewer)[^:]*:\s*(\d+)%", re.I)


def _cancellation_slabs() -> list[tuple[int, int, int]]:
    """(min_days, max_days, pct) parsed from the cancellation policy document."""
    index = get_index()
    allowed = governance.approved_sources()
    text = next((c.text for c in (index.chunks if index else [])
                 if "cancellation_policy" in c.source and (allowed is None or c.source in allowed)), "")
    out = []
    for more, lo, hi, fewer, pct in SLAB_RE.findall(text):
        if more:
            out.append((int(more) + 1, 10_000, int(pct)))
        elif lo:
            out.append((int(lo), int(hi), int(pct)))
        else:
            out.append((0, int(fewer), int(pct)))
    return out


def cancellation_note(question: str) -> str:
    """'Cancel 20 days before' -> the exact slab, so the model doesn't misread the table."""
    if not CANCEL_Q_RE.search(question) or not (m := DAYS_BEFORE_RE.search(question)):
        return ""
    days = int(m.group(1))
    for lo, hi, pct in _cancellation_slabs():
        if lo <= days <= hi:
            band = f"more than {lo - 1} days" if hi == 10_000 else f"{lo} to {hi} days" if lo else f"{hi} days or fewer"
            return (f"\n\nCANCELLATION CHARGE (computed from the Cancellation Policy; state exactly this): cancelling {days} days "
                    f"before departure falls in the '{band}' slab: {pct}% of the package cost per person. Airline tickets, visa "
                    f"fees and non-refundable hotels follow supplier rules.")
    return ""


async def _prepare(messages: list[dict], on_status=None, conversation_id: str | None = None) -> tuple[list[dict], list[dict], dict]:
    """Build the model input and return it with the sources used and the structured results for UI cards.

    Context, in order of trust: package matcher and schedule/hotel lookups (exact,
    computed in code) > retrieved company documents > web results (fallback only).
    """
    sync.refresh_structured()  # a saved price/offer/schedule edit shows in this very answer
    user_turns = [m["content"] for m in messages if m["role"] == "user"]
    question = user_turns[-1] if user_turns else ""
    query = " ".join(user_turns[-2:])  # last two turns keep follow-ups in context
    hits = await _retrieve(query, k=3)

    knowledge = "\n\n".join(c.text for c, _ in hits) or "(no relevant excerpts found)"
    prices = pricing.price_map(conversation_id)  # live demand-based prices, or this chat's held quotes
    system = SYSTEM_PROMPT.format(catalogue=catalogue_brief(prices), knowledge=knowledge)
    # Discovery questions ("honeymoon in the mountains"): packages ranked in code; the model explains them.
    recs = recommend.recommend(user_turns, prices) if _is_discovery(question) else []
    if recs:
        system += recommend.block(recs, ask=not recommend.knows_who_or_what(user_turns))
    else:
        # Filter on the whole conversation so follow-ups ("what about in May?") keep earlier criteria.
        matches = matches_block(" ".join(user_turns[-4:]), prices)
        if matches:
            system += "\nMATCHES FOR THIS CUSTOMER (computed exactly from the catalogue; trust these over your own reading)\n" + matches

    structured, lookup_sources, results = lookup_schedules(question, parse_prefs(question).not_offered)
    if not structured and _is_travel_followup(question, user_turns):  # "and trains?" / "what about from Mumbai?"
        structured, lookup_sources, results = lookup_schedules(" ".join(user_turns[-2:]))
    if structured:
        system += "\n\nLOOKUP RESULTS\n" + structured
    if any(r["items"] for r in results):
        system += CARDS_NOTE.format(kinds=", ".join(r["kind"] for r in results if r["items"]))
    if ITINERARY_RE.search(question) and not COMPARE_RE.search(question):
        priced = pricing.priced_packages(conversation_id)
        pkg = (_packages_named(question, priced) or [None])[0] or _last_shown_package(conversation_id, priced)
        if pkg and (card := rich.itinerary_card(pkg)):
            results.append({"kind": "itinerary", "title": f"Day-by-day plan · {pkg['name']}", **card})
            days = "\n".join(f"Day {d['day']}: {d['title']}. {d['details']}" for d in card["days"])
            system += (f"\n\nITINERARY ({pkg['name']}, {pkg['nights']}N/{pkg['days']}D), from our itinerary document:\n{days}\n"
                       "The customer sees this day-by-day plan as a timeline card. Give a 2-3 sentence overview of the "
                       "highlights; don't repeat every day. Do not add a PACKAGES line.")
    if VISA_RE.search(question):
        cards = rich.visa_cards(question) or (rich.visa_cards(" ".join(user_turns[-2:])) if len(user_turns) > 1 else [])
        for c in cards:
            results.append({"kind": "visa", "title": f"Visa checklist · {c['destination']}", **c})
        if cards:
            system += VISA_NOTE.format(dest=", ".join(c["destination"] for c in cards), fees="; ".join(c["fees"] for c in cards))
    figures: list[int] = []  # amounts computed in code for this answer (returned with it, for checking)
    if note := cancellation_note(question):
        system += note
        priced = pricing.priced_packages(conversation_id)
        pkg = (_packages_named(question, priced) or [None])[0] or _last_shown_package(conversation_id, priced)
        pct = int(re.search(r"(\d+)% of the package cost", note).group(1))
        if pkg:
            said = next((t for t in reversed(user_turns) if not quotes.travellers(t)[2]), "")
            adults = quotes.travellers(said)[0] if said else 1
            each = round(pkg["price"] * pct / 100)
            figures += [pkg["price"], each, each * adults]
            system += (f" For {pkg['name']} at ₹{pkg['price']:,} per person, that is ₹{each:,} per person"
                       + (f", ₹{each * adults:,} for {adults} adults" if adults > 1 else "") + ". Use exactly these figures.")

    # Cost for N travellers and promotions: computed in code from the catalogue and the offers sheet.
    wants_cost, wants_offer = quotes.COST_RE.search(question), quotes.OFFER_RE.search(question)
    if wants_cost or wants_offer:
        priced = pricing.priced_packages(conversation_id)
        pkg = (_packages_named(question, priced) or [None])[0]
        named_other = parse_prefs(question).not_offered  # "offers on Japan?": don't price an earlier package instead
        if not pkg and not named_other and (wants_cost or len(question.split()) <= 8):  # "total for 3 adults?" -> package in focus
            pkg = _last_shown_package(conversation_id, priced) or (_packages_named(" ".join(user_turns[-2:]), priced) or [None])[0]
        if pkg:
            # traveller count from this message if stated, else from the recent conversation
            said = next((t for t in reversed(user_turns) if not quotes.travellers(t)[2]), question)
            q = quotes.quote(pkg, said)
            results.append({"kind": "quote", "title": f"Price quote · {pkg['name']}", **q})
            system += quotes.quote_block(q)
        elif wants_offer:
            system += quotes.offers_overview()

    sources = _sources(hits) if not lookup_sources else lookup_sources  # schedule answers cite the schedule data only
    if any(r["kind"] == "quote" for r in results):  # totals and offers come from these two files
        quote_src = [{"source": "promotions/current_offers.xlsx", "title": "Current Offers", "category": "promotions"},
                     {"source": "packages/packages_master.csv", "title": "Packages Master", "category": "packages"}]
        sources = quote_src + [x for x in sources if x["source"] not in {q["source"] for q in quote_src}][:1]
    reason = websearch.should_search(question, [c.text for c, _ in hits], bool(structured), parse_prefs(question).not_offered)
    if reason:
        if on_status:
            await on_status("Searching the web…")
        web = await websearch.search(question)
        if web:
            system += "\n\n" + websearch.results_block(web)
            sources = [{"source": r["url"], "title": r["title"], "category": "web", "url": r["url"]} for r in web[:3]] + sources[:1]
            results.append({"kind": "web", "title": "From the web", "items": [
                {"id": r["url"], "title": r["title"], "url": r["url"], "site": urlparse(r["url"]).netloc.removeprefix("www."),
                 "snippet": (r.get("snippet") or "")[:220]} for r in web[:4]]})
    if recs and (any(r.get("items", True) and r["kind"] != "web" for r in results)):
        recs = []  # a lookup, quote, visa or itinerary answer: no recommendation cards
    ctx = {"question": question, "results": results, "recommended": [p["id"] for p, _, _ in recs], "figures": figures}
    return [{"role": "system", "content": system}] + messages, sources, ctx


# Questions about a policy or what a package includes are answered from documents, not with recommendations.
NOT_DISCOVERY_RE = re.compile(
    r"\b(cancel\w*|refund\w*|pay(ment)?s?|emi|instal\w*|insurance|includ\w*|exclud\w*|meals?|documents?|"
    r"date change|reschedul\w*|(?:is|are) (?:the |it |price |prices )*per person|twin|single supplement|complain\w*|"
    r"book (it|this|that)|i want to book|cater\w*|diet\w*|jain|vegetarian|vegan|halal)\b", re.I)
RECOMMEND_ASK_RE = re.compile(r"\b(suggest|recommend|options?|ideas?|show|looking for|want|plan\w*|which|any|have|something|where)\b", re.I)


def _is_discovery(question: str) -> bool:
    """A request to find packages: says what they want (place, trip type, budget, interests) or asks for options."""
    if NOT_DISCOVERY_RE.search(question) or COMPARE_RE.search(question) or ITINERARY_RE.search(question) \
            or VISA_RE.search(question) or quotes.COST_RE.search(question) or quotes.OFFER_RE.search(question):
        return False
    p = parse_prefs(question)
    if any(travel_wants(question)) and not (ASKS_PACKAGES_RE.search(question) or recommend.themes_in(question) or p.trip_type):
        return False  # "hotels in Bali", "flights to Dubai": a lookup, not a package search
    if p.not_offered and not (p.destinations or p.trip_type or p.budget or recommend.themes_in(question)):
        return False  # only a place we don't cover: answer honestly, don't push packages
    return recommend.has_signal(question) or bool(ASKS_PACKAGES_RE.search(question) and RECOMMEND_ASK_RE.search(question))


def _sources(hits) -> list[dict]:
    out, seen = [], set()
    for c, _ in hits:
        if c.source not in seen:
            seen.add(c.source)
            out.append({"source": c.source, "title": c.title, "category": c.category})
    return out


def _is_travel_followup(question: str, user_turns: list[str]) -> bool:
    """Short follow-up to a flight/train/bus/stay question that only adds a mode or a place."""
    if len(user_turns) < 2 or len(question.split()) > 8:
        return False
    if COMPARE_RE.search(question) or ITINERARY_RE.search(question) or VISA_RE.search(question) or ASKS_PACKAGES_RE.search(question):
        return False
    if not any(travel_wants(user_turns[-2])):
        return False
    return any(travel_wants(question)) or bool(find_places(question).all)


# Lines that list items; when cards show the items, these duplicate them.
_LIST_LINE = re.compile(r"^\s*(?:[-*•+]|\d+[.)])\s+|^\s*\|")


def _trim_for_cards(reply: str, results: list[dict]) -> str:
    """Small models re-list every option even when told not to; the cards already show them, so keep only the prose."""
    if not any(r["kind"] in TRAVEL_KINDS | {"compare", "itinerary"} for r in results):
        return reply
    kept = [ln for ln in reply.splitlines() if not _LIST_LINE.match(ln)]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    # Drop a dangling lead-in like "Here's a quick comparison:" whose list we removed.
    text = re.sub(r"(?m)[^.!?\n]*:[ \t]*$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    # If only the generic "a consultant can book" line survived, use a plain summary instead.
    substance = " ".join(x for x in re.split(r"(?<=[.!?])\s+", text) if "consultant" not in x.lower())
    return text if len(substance) >= 25 else _cards_summary(results)


def _cards_summary(results: list[dict]) -> str:
    """Plain summary used when nothing but a list was written."""
    parts = []
    for r in results:
        if r["kind"] in ("flights", "trains", "buses", "stays"):
            noun = {"flights": "flight", "trains": "train", "buses": "bus", "stays": "place to stay"}[r["kind"]]
            plural = {"flights": "flights", "trains": "trains", "buses": "buses", "stays": "places to stay"}[r["kind"]]
            cheapest = min((i["fare"] for i in r["items"] if i.get("fare")), default=None)
            line = f"I found {r['total']} {noun if r['total'] == 1 else plural} ({r['title'].split('·')[-1].strip()})"
            parts.append(line + (f", from ₹{cheapest:,}." if cheapest else "."))
        elif r["kind"] == "compare":
            parts.append("Here's a side-by-side comparison of " + " and ".join(p["name"] for p in r["packages"]) + ".")
        elif r["kind"] == "itinerary":
            parts.append(f"Here's the day-by-day plan for {r['name']}.")
    parts.append("A travel consultant can confirm live availability and book any of these for you.")
    return " ".join(parts)


# ---------------- instant answers for plain lookups ----------------
# "Flights from Delhi to Bali", "homestays in Udaipur": the cards carry the answer, so a short
# summary written in code is instant and exact. Questions that need judgement still go to the model.
NEEDS_MODEL_RE = re.compile(
    r"\b(which|should|recommend|suggest|better|best (for|option|way)|why|worth|safe|advice|advise|explain|"
    r"difference|compare|vs|versus|tell me (about|more)|what (is|are) the (best|good)|good for|suitable|"
    r"plan|itinerar|visa|package|holiday|honeymoon|tour|trip|budget for|how much (will|would)|total cost)\b", re.I)
LOOKUP_KINDS = ("flights", "trains", "buses", "stays")


def _offer_only(ctx: dict) -> bool:
    """'Any offer on Vietnam?': the answer is entirely the computed offer status, so write it in code."""
    q, results = ctx.get("question", ""), ctx.get("results", [])
    return (len(results) == 1 and results[0]["kind"] == "quote" and bool(quotes.OFFER_RE.search(q))
            and not quotes.COST_RE.search(q) and len(q.split()) <= 16)


def _offer_reply(ctx: dict) -> str:
    r = ctx["results"][0]
    name, who = r["package"]["name"], f"{r['adults']} adult{'s' if r['adults'] != 1 else ''}"
    now = [o for o in r["offers"] if o["applies"]]
    later = [o for o in r["offers"] if o["status"] == "upcoming"]
    other = [o for o in r["offers"] if not o["applies"] and o["status"] == "active"]
    parts = []
    if r["discount"]:
        d = r["discount"]
        parts.append(f"Yes. For **{name}**, the offer you can use today is **{d['title']}**"
                     f"{', for ' + d['why'] if d['why'] else ''}: **₹{d['amount']:,} off** for {who}, "
                     f"bringing the total to **₹{r['total']:,}** instead of ₹{r['subtotal']:,}. Conditions: {d['conditions']}.")
    elif now:
        parts.append(f"For **{name}** there's no price discount today, but **{now[0]['title']}** applies: {now[0]['description']}")
    else:
        parts.append(f"There's no offer on **{name}** that applies today; the price is ₹{r['subtotal']:,} for {who}.")
    perks = [o for o in now if not o["saving"]]
    if perks and r["discount"]:
        parts.append("Also included: " + "; ".join(f"**{o['title']}** ({o['description'].rstrip('.')})" for o in perks) + ".")
    if later:
        parts.append("Coming up: " + "; ".join(f"**{o['title']}** ({o['benefit']}), bookable {o['window']}" for o in later) + ".")
    if other:
        parts.append("Not applicable to you: " + "; ".join(f"{o['title']} ({o['why']})" for o in other) + ".")
    if r["children"]:
        parts.append(f"Prices above are for the adults; child prices for your {r['children']} "
                     f"child{'ren' if r['children'] > 1 else ''} are confirmed by a consultant.")
    if r["assumed"]:
        parts.append("I've assumed 2 adults sharing a room; tell me your group size for an exact total.")
    parts.append("Tap **Request booking** and a travel consultant will " + ("lock in the offer." if now else "confirm the price."))
    return " ".join(parts)


def _code_reply(ctx: dict) -> str:
    """Replies written entirely in code: lookups, offer status, price quotes."""
    if _plain_lookup(ctx):
        return _instant_reply(ctx)
    return _offer_reply(ctx) if _offer_only(ctx) else _cost_reply(ctx)


def _cost_only(ctx: dict) -> bool:
    """'How much for the 3 of us?': the answer is the computed quote, so write it in code (no model sums)."""
    q, results = ctx.get("question", ""), ctx.get("results", [])
    return (len(results) == 1 and results[0]["kind"] == "quote" and bool(quotes.COST_RE.search(q))
            and not quotes.OFFER_RE.search(q) and len(q.split()) <= 16 and not NEEDS_MODEL_RE.search(q))


def _cost_reply(ctx: dict) -> str:
    r = ctx["results"][0]
    pk, a, c = r["package"], r["adults"], r["children"]
    who = f"{a} adult{'s' if a != 1 else ''}" + (f" and {c} child{'ren' if c > 1 else ''}" if c else "")
    parts = [f"For **{who}**, **{pk['name']}** ({pk['nights']}N/{pk['days']}D) comes to **₹{r['total']:,}**"
             + (f" (₹{r['per_adult']:,} per adult)" if a > 1 else "") + "."]
    if any("supplement" in line["label"].lower() for line in r["lines"]):
        sup = sum(line["amount"] for line in r["lines"] if "supplement" in line["label"].lower())
        parts.append(f"That includes the single supplement of ₹{sup:,}, as one adult has a room alone.")
    if d := r["discount"]:
        parts.append(f"**{d['title']}** is applied: ₹{d['amount']:,} off the ₹{r['subtotal']:,} price"
                     + (f" ({d['why']})" if d.get("why") else "") + f". Conditions: {d['conditions']}.")
    later = [o for o in r["offers"] if o["status"] == "upcoming"]
    if later:
        parts.append("Coming up: " + "; ".join(f"**{o['title']}** ({o['benefit']}), bookable {o['window']}" for o in later) + ".")
    if c:
        parts.append(f"Child prices aren't in our price list, so a consultant confirms the cost for the {'children' if c > 1 else 'child'}.")
    if r["assumed"]:
        parts.append("I've assumed 2 adults sharing a room; tell me your group size for an exact total.")
    parts.append("Flights, visas and other exclusions are extra unless the package says so. The price card shows the "
                 "breakdown; tap **Request booking** and a travel consultant will confirm the price.")
    return " ".join(parts)


def _plain_lookup(ctx: dict) -> bool:
    q = ctx.get("question", "")
    results = ctx.get("results", [])
    return (bool(results) and all(r["kind"] in LOOKUP_KINDS for r in results)
            and len(q.split()) <= 20 and not NEEDS_MODEL_RE.search(q))


def _instant_reply(ctx: dict) -> str:
    """Exact one-paragraph summary of lookup results (and of anything we don't have)."""
    q = ctx.get("question", "")
    asked = requested_count(q)
    parts: list[str] = []
    found = [r for r in ctx["results"] if r["items"]]
    for r in ctx["results"]:
        items, kind = r["items"], r["kind"]
        if not items:
            parts.append(f"We don't have {r['missing']} for {r['where']} in our data." if r.get("where") else f"We don't have {r['missing']} in our data.")
            continue
        n = r["total"]
        if kind == "stays":
            label = r["title"].split(" in ")[0].lower()
            where = r["title"].split(" in ", 1)[-1]
            noun = label if n != 1 else {"hotels": "hotel", "stays": "place to stay", "homestays": "homestay",
                                          "hostels": "hostel", "villas": "villa", "guesthouses": "guesthouse",
                                          "resorts": "resort", "service apartments": "service apartment",
                                          "houseboats": "houseboat", "boutique hotels": "boutique hotel",
                                          "heritage stays": "heritage stay"}.get(label, label)
            line = f"I found **{n} {noun}** in {where}, from **₹{min(i['fare'] for i in items):,}/night**."
            top = max(items, key=lambda i: (i["rating"], -i["fare"]))
            line += f" Top rated: {top['name']} ({top['rating']}★, {top['area']})."
        else:
            route = r["title"].split("·")[-1].strip()
            route = route if "→" in route else f"from {route}" if "from" in q.lower() else f"to {route}"
            noun = {"flights": ("flight", "flights"), "trains": ("train", "trains"), "buses": ("bus", "buses")}[kind][n != 1]
            line = f"I found **{n} {noun}** {'for ' if '→' in route else ''}{route}."
            priced = [i for i in items if i.get("fare")]
            cheapest = min(priced, key=lambda i: i["fare"]) if priced else None
            fastest = min(items, key=lambda i: i["duration_min"])
            def name(i):
                return {"flights": lambda: f"{i['airline']} {i['flight_no']}", "trains": lambda: i["name"],
                        "buses": lambda: f"{i['operator']} · {i['bus_type']}"}[kind]()
            if n == 1:
                line = f"I found **1 {noun}** {'for ' if '→' in route else ''}{route}: {name(items[0])}, {items[0]['departure']} → {items[0]['arrival']}" + \
                       (f", from ₹{items[0]['fare']:,}." if items[0].get("fare") else ".")
            else:
                if cheapest:
                    extra = (" non-stop" if kind == "flights" and cheapest["stops"] == 0 else
                             f", 1 stop via {cheapest['via']}" if kind == "flights" else "")
                    line += f" Cheapest: {name(cheapest)} at **₹{cheapest['fare']:,}**{extra}."
                if fastest is not cheapest:
                    line += f" Fastest: {name(fastest)}, {fastest['duration']}" + (" non-stop." if kind == "flights" and fastest["stops"] == 0 else ".")
        if asked and r["total"] < asked:
            line += f" You asked for {asked}; that's all we have."
        parts.append(line)
    if found:
        parts.append("Tap **Request booking** on any option and a travel consultant will confirm live availability and book it.")
    else:
        parts.append("A travel consultant can look for other options for you.")
    return " ".join(parts)


def _packages_named(text: str, priced: dict[str, dict]) -> list[dict]:
    """First package for each destination the customer named, in order."""
    out = []
    for d in parse_prefs(text).destinations:
        p = next((priced[x["id"]] for x in packages_for_destination(d) if x["id"] in priced), None)
        if p and p not in out:
            out.append(p)
    return out


def _last_shown_package(conversation_id: str | None, priced: dict[str, dict]) -> dict | None:
    if not conversation_id:
        return None
    for m in reversed(db.recent_messages(conversation_id, 10)):
        if m["role"] == "assistant" and m["packages"]:
            return priced.get(m["packages"][0])
    return None


def _finish(raw: str, hits: list, conversation_id: str | None = None, ctx: dict | None = None) -> dict:
    """Clean the reply and attach cards: packages, lookups, comparison table, itinerary, visa, web."""
    reply, pkg_ids = _extract_packages(raw)
    priced = pricing.priced_packages(conversation_id)
    packages = [priced[i] for i in pkg_ids if i in priced]
    ctx = ctx or {}
    question, results = ctx.get("question", ""), list(ctx.get("results", []))

    if ctx.get("recommended"):  # ranked in code: the cards don't depend on which ids the model wrote
        packages = [priced[i] for i in ctx["recommended"] if i in priced]
    # Flight/train/bus/stay/visa answers don't get stray package cards unless they asked about packages.
    if any(r["kind"] in TRAVEL_KINDS for r in results) and not ASKS_PACKAGES_RE.search(question):
        packages = []

    if COMPARE_RE.search(question):
        cand = packages if len(packages) >= 2 else _packages_named(question, priced)
        if len(cand) >= 2:
            results.append({"kind": "compare", "title": "Side-by-side comparison", **rich.compare_card(cand)})
            packages = []
    elif ITINERARY_RE.search(question) and not any(r["kind"] == "itinerary" for r in results):
        pkg = (_packages_named(question, priced) or packages or [None])[0] or _last_shown_package(conversation_id, priced)
        if pkg and (card := rich.itinerary_card(pkg)):
            results.append({"kind": "itinerary", "title": f"Day-by-day plan · {pkg['name']}", **card})
            packages = []
    results = [r for r in results if r.get("items", True)]  # empty lookups only informed the wording
    if any(r["kind"] in ("itinerary", "compare") for r in results):
        packages = []  # the timeline / table already shows the package
    return {"reply": _trim_for_cards(reply, results), "packages": packages, "sources": hits[:4], "results": results,
            "figures": ctx.get("figures", [])}


def _last_user(messages: list[dict]) -> str:
    return next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")


def _ms(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)


async def answer(messages: list[dict], conversation_id: str | None = None) -> dict:
    t0 = time.perf_counter()
    if reply := canned_reply(_last_user(messages)):
        return {**_canned_result(reply), "metrics": {"path": "canned", "total_ms": _ms(t0)}}
    model_input, sources, ctx = await _prepare(messages, conversation_id=conversation_id)
    prep_ms = _ms(t0)
    if _plain_lookup(ctx) or _offer_only(ctx) or _cost_only(ctx):
        result = _finish(_code_reply(ctx), sources, conversation_id, ctx)
        return {**result, "metrics": {"path": "instant", "prep_ms": prep_ms, "total_ms": _ms(t0)}}
    stats: dict = {}
    raw = await llm.chat(model_input, stats=stats)
    return {**_finish(raw, sources, conversation_id, ctx),
            "metrics": {"path": "model", "prep_ms": prep_ms, "total_ms": _ms(t0), "prompt_chars": sum(len(m["content"]) for m in model_input), **stats}}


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
    """Yield ("status", text) while preparing, ("token", text) while generating, then ("done", result).

    The done result carries `metrics`: path (canned / instant / model), prep, first-token and total
    times in ms, and the model's prompt/output token counts."""
    t0 = time.perf_counter()
    if reply := canned_reply(_last_user(messages)):
        first = _ms(t0)
        for i in range(0, len(reply), 24):  # stream it so it feels like the normal reply
            yield "token", reply[i:i + 24]
            await asyncio.sleep(0.01)
        yield "done", {**_canned_result(reply), "metrics": {"path": "canned", "first_token_ms": first, "total_ms": _ms(t0)}}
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
    model_input, hits, ctx = prep.result()
    prep_ms = _ms(t0)
    if _plain_lookup(ctx) or _offer_only(ctx) or _cost_only(ctx):  # exact summary in code: no model call
        reply = _code_reply(ctx)
        first = _ms(t0)
        for i in range(0, len(reply), 24):
            yield "token", reply[i:i + 24]
            await asyncio.sleep(0.01)
        yield "done", {**_finish(reply, hits, conversation_id, ctx),
                       "metrics": {"path": "instant", "prep_ms": prep_ms, "first_token_ms": first, "total_ms": _ms(t0)}}
        return
    cleaner, raw, stats, first = StreamCleaner(), [], {}, None
    async for token in llm.chat_stream(model_input, stats=stats):
        raw.append(token)
        if text := cleaner.feed(token):
            first = first if first is not None else _ms(t0)
            yield "token", text
    if text := cleaner.flush():
        first = first if first is not None else _ms(t0)
        yield "token", text
    yield "done", {**_finish("".join(raw), hits, conversation_id, ctx),
                   "metrics": {"path": "model", "prep_ms": prep_ms, "first_token_ms": first, "total_ms": _ms(t0),
                               "prompt_chars": sum(len(m["content"]) for m in model_input), **stats}}
