"""Generate realistic SAMPLE conversations and leads so the dashboard has data.

    .venv/bin/python -m app.seed            # replace existing seeded data
    .venv/bin/python -m app.seed --days 90 --per-day 8

Seeded conversation ids start with "seed-" so real chats are never touched.
Customer messages go through the same tagging code as live chats.
All names and phone numbers are fictional.
"""
from __future__ import annotations

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta, timezone

from . import db, tagging
from .knowledge.catalogue import load_packages

RNG = random.Random(42)

# Destination demand weights. "trend" > 0 means interest grows over the period.
DESTINATIONS = {
    # offered
    "Bali": (14, 0.2), "Dubai": (13, 0.0), "Thailand": (12, 0.1), "Switzerland": (9, 0.0), "Kerala": (8, -0.2),
    "Singapore": (8, 0.0), "Vietnam": (7, 0.8), "Greece": (6, 0.3), "Andaman": (6, 0.0), "Rajasthan": (5, -0.1),
    "Europe": (6, 0.1), "Abu Dhabi": (3, 0.0),
    # not offered: unmet demand
    "Japan": (8, 1.2), "Maldives": (9, 0.2), "Bhutan": (4, 0.5), "Sri Lanka": (4, 0.3), "Kashmir": (5, 0.4),
    "Turkey": (3, 0.6), "Australia": (2, 0.0), "Mauritius": (3, 0.0), "Ladakh": (3, 0.3), "Nepal": (2, 0.0),
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
TRIP = {
    "honeymoon": ["honeymoon", "trip for me and my wife", "romantic getaway for a couple", "anniversary trip"],
    "family": ["family holiday with kids", "family trip with my parents", "trip for a family of 4"],
    "group": ["trip with friends", "group tour for 6 friends"],
    "solo": ["solo trip", "short break"],
}
BUDGETS = ["under 50k", "under 1 lakh", "around 1.5 lakh", "budget 80k", "under 2 lakh", "around 3 lakh", "within 60,000"]

# What customers say they enjoy, per destination. Growth > 0 rises over the 60 days (for the interest-trend panel).
DEST_INTERESTS = {
    "Bali": ["beaches", "temples and culture", "nightlife"], "Thailand": ["beaches", "nightlife", "street food"],
    "Dubai": ["desert safari", "shopping", "theme parks"], "Singapore": ["theme parks", "food", "shopping"],
    "Vietnam": ["street food", "a Ha Long Bay cruise", "history"], "Switzerland": ["snow and mountains", "scenic trains"],
    "Greece": ["beaches", "history"], "Kerala": ["backwaters and houseboats", "tea gardens"],
    "Rajasthan": ["forts and palaces", "desert safari"], "Andaman": ["beaches", "scuba diving"],
}
INTEREST_DEFAULT = ["beaches", "culture", "snow and mountains", "food", "adventure"]
INTEREST_GROWTH = {"street food": 2.5, "scuba diving": 2.0, "nightlife": 1.5, "food": 1.5, "a Ha Long Bay cruise": 1.0,
                   "shopping": -0.6, "snow and mountains": -0.4}

OPENERS = [
    "Suggest a {trip} to {dest} in {month}, we love {interest}",
    "{trip} with {interest}, {budget}. Is {dest} a good pick?",
    "Suggest a {trip} to {dest} in {month}, {budget}",
    "Looking for a {trip} in {month}, {budget}. Any ideas for {dest}?",
    "Do you have {dest} packages for a {trip}?",
    "{dest} {trip} {budget}",
    "Planning a {trip} in {month}. Is {dest} good then?",
    "What's the best {dest} package for a {trip}?",
]
FOLLOWUPS = {
    "price_offers": ["How much does it cost per person?", "Any discount or offers running right now?", "Is there an early bird offer?", "What is the price for 2 people?"],
    "visa": ["Do I need a visa for {dest}?", "What documents are needed for the visa?", "How long does the visa take?"],
    "itinerary": ["Can you share the day by day itinerary?", "What sightseeing is included?"],
    "policy": ["What is the cancellation policy?", "Can I get a refund if I cancel 20 days before?", "Is travel insurance included?"],
    "comparison": ["Compare {dest} and {alt}", "Which is better for us, {dest} or {alt}?"],
    "flights_transport": ["Are flights included?", "Is airport transfer included?"],
    "destination_info": ["What's the weather like in {month}?", "Best time to visit {dest}?", "Is {dest} safe for families?"],
    "booking_intent": ["I want to book this package", "How do I book? We are ready to go", "Are seats available for {month}?"],
    "human_handover": ["Can I talk to someone?", "Please call me back", "I'd like to speak to a consultant"],
    "complaint": ["I'm not happy with the response time on my last booking", "Had a bad experience with my last refund"],
}
FOLLOWUPS |= {
    "flights": ["Flights from {origin} to {fcity}", "Cheapest flight to {fcity} from {origin}",
                "Is there a direct flight from {origin} to {fcity}?", "{origin} to {fcity} flight timings"],
    "trains": ["Train from {tfrom} to {tto}", "Train schedule {tfrom} to {tto}", "Is there an overnight train from {tfrom} to {tto}?"],
    "hotels": ["{stars} star hotels in {hcity}", "Family hotel in {hcity} under 8000 per night", "Where to stay in {hcity}? Any good hotels?",
               "Hotels in {hcity} with breakfast", "Homestays in {hcity}", "Any villa or farmstay near {hcity}?", "Cheap hostels in {hcity}"],
    "buses": ["Bus from {bfrom} to {bto}", "AC sleeper bus {bfrom} to {bto}", "Volvo bus timings {bfrom} to {bto}"],
}
FOLLOWUP_WEIGHTS = {"price_offers": 20, "visa": 13, "itinerary": 9, "policy": 9, "comparison": 8, "flights_transport": 4,
                    "destination_info": 8, "booking_intent": 10, "human_handover": 5, "complaint": 2,
                    "flights": 16, "trains": 6, "hotels": 12, "buses": 5}

# Destination -> city used in flight / hotel searches. Unoffered ones produce unmet demand.
FLIGHT_CITY = {
    "Bali": ["Bali"], "Dubai": ["Dubai"], "Thailand": ["Phuket", "Bangkok", "Krabi"], "Switzerland": ["Zurich"],
    "Kerala": ["Kochi"], "Singapore": ["Singapore"], "Vietnam": ["Hanoi", "Ho Chi Minh"], "Greece": ["Athens"],
    "Andaman": ["Port Blair"], "Rajasthan": ["Jaipur", "Udaipur"], "Europe": ["Paris", "Rome"], "Abu Dhabi": ["Abu Dhabi"],
    "Japan": ["Tokyo", "Osaka"], "Maldives": ["Maldives"], "Bhutan": ["Paro"], "Sri Lanka": ["Colombo"], "Kashmir": ["Srinagar"],
    "Turkey": ["Istanbul"], "Australia": ["Sydney"], "Mauritius": ["Mauritius"], "Ladakh": ["Leh"], "Nepal": ["Kathmandu"],
}
HOTEL_CITY = {
    "Bali": ["Ubud", "Seminyak"], "Thailand": ["Phuket", "Krabi"], "Switzerland": ["Lucerne", "Interlaken", "Zermatt"],
    "Kerala": ["Munnar", "Alleppey"], "Greece": ["Santorini", "Athens"], "Andaman": ["Havelock"], "Rajasthan": ["Jaipur", "Udaipur"],
    "Vietnam": ["Hanoi", "Ha Long Bay"], "Europe": ["Paris", "Rome"],
}
ORIGIN_W = {"Delhi": 30, "Mumbai": 25, "Bengaluru": 18, "Hyderabad": 10, "Chennai": 9, "Kolkata": 8}
# (from, to, weight); the last few have no train in our data -> unmet demand
TRAIN_PAIRS = [("Delhi", "Jaipur", 10), ("Jaipur", "Udaipur", 8), ("Delhi", "Agra", 9), ("Bengaluru", "Kochi", 7),
               ("Chennai", "Kochi", 4), ("Kochi", "Alleppey", 5), ("Mumbai", "Goa", 7), ("Jaipur", "Jodhpur", 4),
               ("Delhi", "Udaipur", 4), ("Kolkata", "Darjeeling", 3), ("Lucerne", "Interlaken", 3), ("Venice", "Rome", 2),
               ("Delhi", "Goa", 4), ("Delhi", "Srinagar", 3), ("Mumbai", "Kochi", 3), ("Bengaluru", "Goa", 3)]
# (from, to, weight); the last few have no bus in our data -> unmet demand
BUS_PAIRS = [("Jaipur", "Udaipur", 8), ("Delhi", "Manali", 9), ("Delhi", "Jaipur", 7), ("Bengaluru", "Kochi", 6),
             ("Kochi", "Munnar", 7), ("Mumbai", "Goa", 8), ("Bengaluru", "Goa", 5), ("Udaipur", "Jodhpur", 3),
             ("Delhi", "Rishikesh", 4), ("Chennai", "Pondicherry", 3), ("Bengaluru", "Coorg", 4)]

# Questions the knowledge base can't answer: these become "information gaps".
GAP_QUESTIONS = [
    ("Are Jain or vegetarian meals available on the Europe tour?", 9),
    ("Is there a child discount for kids under 5?", 11),
    ("Do you offer no-cost EMI?", 10),
    ("Is travel insurance available for seniors above 70?", 6),
    ("What is the baggage allowance on the included flights?", 7),
    ("Are the hotels wheelchair accessible?", 4),
    ("Can we extend the trip by 2 extra nights?", 8),
    ("Is a Bali visa on arrival extension possible?", 3),
    ("Do you have a pet-friendly package?", 2),
    ("Can you arrange a surprise birthday cake at the hotel?", 3),
]
UNANSWERED_REPLY = "I'm sorry, I don't have that detail right now. A travel consultant can confirm this for you."

FIRST = ["Aarav", "Vivaan", "Aditya", "Ananya", "Diya", "Ishaan", "Kavya", "Meera", "Rohan", "Saanvi", "Arjun", "Nisha",
         "Kabir", "Priya", "Rahul", "Sneha", "Vikram", "Pooja", "Neha", "Karan", "Riya", "Siddharth", "Tanvi", "Yash"]
LAST = ["Sharma", "Iyer", "Patel", "Reddy", "Nair", "Gupta", "Singh", "Mehta", "Das", "Kulkarni", "Joshi", "Menon", "Bose", "Rao"]
CHANNELS = [("web", 62), ("app", 23), ("whatsapp", 15)]


def wpick(d: dict | list):
    items = list(d.items()) if isinstance(d, dict) else d
    keys = [k for k, _ in items]
    weights = [w if not isinstance(w, tuple) else w[0] for _, w in items]
    return RNG.choices(keys, weights=weights)[0]


def dest_weight(name: str, progress: float) -> float:
    base, trend = DESTINATIONS[name]
    return max(0.2, base * (1 + trend * (progress - 0.5) * 2))


def packages_for(dest: str) -> list[str]:
    d = dest.lower()
    out = []
    for p in load_packages():
        hay = f"{p['destination']} {p['countries']} {p['region']} {p['name']}".lower()
        if d in hay:
            out.append(p["id"])
    return out[:3]


def build_conversation(progress: float) -> tuple[list[tuple[str, str, dict]], str | None]:
    """Return [(role, text, extra)], and the handover reason if any."""
    weights = {k: dest_weight(k, progress) for k in DESTINATIONS}
    dest = RNG.choices(list(weights), weights=list(weights.values()))[0]
    alt = RNG.choice([d for d in ["Bali", "Thailand", "Dubai", "Vietnam", "Singapore", "Greece", "Switzerland"] if d != dest])
    trip_key = RNG.choices(list(TRIP), weights=[35, 35, 18, 12])[0]
    tfrom, tto = wpick({(a, b): w for a, b, w in TRAIN_PAIRS})
    bfrom, bto = wpick({(a, b): w for a, b, w in BUS_PAIRS})
    if dest == "Kerala" and RNG.random() < 0.6:
        tfrom, tto = RNG.choice([("Bengaluru", "Kochi"), ("Chennai", "Kochi"), ("Kochi", "Alleppey")])
    elif dest == "Rajasthan" and RNG.random() < 0.6:
        tfrom, tto = RNG.choice([("Delhi", "Jaipur"), ("Jaipur", "Udaipur"), ("Delhi", "Udaipur")])
    fill = {
        "dest": dest, "alt": alt, "trip": RNG.choice(TRIP[trip_key]),
        "month": RNG.choice(MONTHS), "budget": RNG.choice(BUDGETS),
        "origin": wpick(ORIGIN_W), "fcity": RNG.choice(FLIGHT_CITY.get(dest, [dest])),
        "hcity": RNG.choice(HOTEL_CITY.get(dest, FLIGHT_CITY.get(dest, [dest]))),
        "stars": RNG.choice([3, 4, 4, 5, 5]), "tfrom": tfrom, "tto": tto,
        "bfrom": bfrom, "bto": bto,
    }
    options = DEST_INTERESTS.get(dest, INTEREST_DEFAULT)
    fill["interest"] = RNG.choices(options, weights=[max(0.2, 1 + INTEREST_GROWTH.get(i, 0) * progress) for i in options])[0]

    turns: list[tuple[str, str, dict]] = []
    offered = bool(packages_for(dest))
    # About a third of customers start with logistics: a flight, train or hotel question.
    if RNG.random() < 0.35:
        kind = RNG.choices(["flights", "hotels", "trains", "buses"], weights=[46, 30, 14, 10])[0]
        turns.append(("user", RNG.choice(FOLLOWUPS[kind]).format(**fill), {}))
        has_data = offered or kind in ("trains", "buses")
        web = not has_data and RNG.random() < 0.65
        turns.append(("assistant", "Here are the options from our data." if has_data else
                      ("We don't have schedules for that in our data; here's what I found online." if web else UNANSWERED_REPLY),
                      {"answered": int(has_data or web), "web_used": int(web), "gap": not (has_data or web)}))
        if RNG.random() < 0.45:  # many logistics chats end here: never see a package
            return turns, None
    opener = RNG.choice(OPENERS)
    if "{interest}" not in opener and RNG.random() < 0.45:
        opener += ". We'd love {interest}"
    opener = opener.format(**fill)
    turns.append(("user", opener, {}))
    if offered:
        turns.append(("assistant", f"Here are our {dest} options that fit what you're looking for.", {"packages": packages_for(dest), "answered": 1}))
    else:
        turns.append(("assistant", f"We don't have {dest} packages at the moment, but here are similar trips we offer.", {"packages": packages_for(alt), "answered": 1}))

    reason = None
    for _ in range(RNG.choices([0, 1, 2, 3], weights=[20, 40, 28, 12])[0]):
        if RNG.random() < 0.12:
            q = wpick(GAP_QUESTIONS)
            turns.append(("user", q, {}))
            turns.append(("assistant", UNANSWERED_REPLY, {"answered": 0, "gap": True}))
            reason = reason or "unanswered"
            continue
        intent = wpick(FOLLOWUP_WEIGHTS)
        q = RNG.choice(FOLLOWUPS[intent]).format(**fill)
        turns.append(("user", q, {}))
        if intent in ("flights", "trains", "hotels") and not offered:
            # No schedule/hotel data for this place: answered from the web most of the time
            web = RNG.random() < 0.65
            turns.append(("assistant", "We don't have schedules for that in our data; here's what I found online." if web else UNANSWERED_REPLY,
                          {"answered": 1 if web else 0, "web_used": int(web), "gap": not web}))
            continue
        turns.append(("assistant", "Sure, here are the details.", {"packages": packages_for(dest)[:1] if intent in ("price_offers", "booking_intent") else [], "answered": 1}))
        if intent in ("booking_intent", "human_handover", "complaint"):
            reason = {"booking_intent": "booking_intent", "human_handover": "customer_request", "complaint": "complaint"}[intent]
    if not offered and reason is None:
        reason = "destination_not_offered"
    return turns, reason


def lead_probability(reason: str | None) -> float:
    return {"booking_intent": 0.6, "customer_request": 0.75, "complaint": 0.4, "destination_not_offered": 0.22, "unanswered": 0.15}.get(reason or "", 0.04)


def clear_seed(c):
    c.execute("DELETE FROM leads WHERE conversation_id LIKE 'seed-%'")
    c.execute("DELETE FROM messages WHERE conversation_id LIKE 'seed-%'")
    c.execute("DELETE FROM conversations WHERE id LIKE 'seed-%'")


def seed(days: int = 60, per_day: float = 9.0):
    db.init()
    end = datetime.now(timezone.utc).replace(microsecond=0)
    start = end - timedelta(days=days)
    n_conv = n_msg = n_lead = 0

    with db.connect() as c:
        clear_seed(c)
        for day in range(days):
            progress = day / max(days - 1, 1)
            date = start + timedelta(days=day)
            weekend = date.weekday() >= 5
            volume = per_day * (0.8 + 0.5 * progress) * (1.35 if weekend else 1.0)
            for _ in range(max(1, int(RNG.gauss(volume, volume * 0.25)))):
                cid = f"seed-{uuid.UUID(int=RNG.getrandbits(128))}"
                t = date + timedelta(hours=RNG.choices(range(24), weights=[1,1,1,1,1,2,3,5,7,8,9,9,8,8,8,8,8,9,10,11,11,9,6,3])[0], minutes=RNG.randint(0, 59))
                turns, reason = build_conversation(progress)
                channel = wpick(CHANNELS)
                c.execute("INSERT INTO conversations(id, channel, started_at, updated_at) VALUES (?,?,?,?)",
                          (cid, channel, t.isoformat(), (t + timedelta(minutes=2 * len(turns))).isoformat()))
                n_conv += 1
                profile = {"budget": None, "travel_month": None, "destinations": []}
                for role, text, extra in turns:
                    t += timedelta(seconds=RNG.randint(20, 120))
                    if role == "user":
                        tags = tagging.tag_user_turn(text)
                        for k in ("budget", "travel_month"):
                            profile[k] = tags[k] or profile[k]
                        profile["destinations"] += tags["destinations"] + tags["not_offered"]
                        row = {"conversation_id": cid, "role": "user", "content": text, "created_at": t.isoformat(),
                               **tags, "destinations": json.dumps(tags["destinations"]), "not_offered": json.dumps(tags["not_offered"])}
                        c.execute(f"INSERT INTO messages({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
                    else:
                        if extra.get("gap"):
                            fb = RNG.choices([None, -1, 1], weights=[55, 40, 5])[0]
                        else:
                            fb = RNG.choices([None, 1, -1], weights=[70, 25, 5])[0]
                        c.execute(
                            "INSERT INTO messages(conversation_id, role, content, created_at, packages, sources, answered, feedback, web_used) VALUES (?,?,?,?,?,?,?,?,?)",
                            (cid, "assistant", text, t.isoformat(), json.dumps(extra.get("packages", [])), "[]", extra.get("answered", 1), fb,
                             extra.get("web_used", 0)),
                        )
                    n_msg += 1

                if RNG.random() < lead_probability(reason):
                    age_days = (end - t).days
                    status = RNG.choices(["new", "contacted", "converted", "lost"],
                                         weights=[70, 25, 3, 2] if age_days < 3 else [10, 40, 30, 20])[0]
                    dest = (profile["destinations"] or [""])[0]
                    travellers = RNG.choice([1, 2, 2, 2, 3, 4, 4, 5, 6])
                    has_email = RNG.random() < 0.6
                    name = f"{RNG.choice(FIRST)} {RNG.choice(LAST)}"
                    c.execute(
                        "INSERT INTO leads(conversation_id, name, phone, email, preferred_time, destination, travel_month, travellers, budget, notes, reason, intent_score, status, created_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, name, f"+91 90000 {RNG.randint(10000, 99999)}",
                         f"{name.split()[0].lower()}.{RNG.randint(10, 99)}@example.com" if has_email else None,
                         RNG.choice(["Anytime", "Morning (9–12)", "Afternoon (12–4)", "Evening (4–8)"]),
                         dest, MONTHS[profile["travel_month"] - 1] if profile["travel_month"] else "",
                         travellers, profile["budget"], None, reason,
                         tagging.intent_score(profile, reason, has_email, travellers), status, t.isoformat()),
                    )
                    n_lead += 1
    print(f"Seeded {n_conv} conversations, {n_msg} messages, {n_lead} leads over {days} days (SAMPLE data).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--per-day", type=float, default=9.0)
    a = ap.parse_args()
    seed(a.days, a.per_day)
