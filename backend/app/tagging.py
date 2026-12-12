"""Rule-based tagging of each turn for analytics and handover.

Kept rule-based (no extra LLM call) so it adds no latency on a local model and
gives stable, explainable categories for the dashboard.
"""
from __future__ import annotations

import re

from .knowledge.matcher import parse_prefs
from .knowledge.schedules import travel_demand

# Order matters: first match wins.
INTENT_RULES: list[tuple[str, list[str]]] = [
    ("human_handover", ["talk to", "speak to", "call me", "callback", "call back", "human", "agent", "consultant", "contact me", "representative"]),
    ("complaint", ["complain", "complaint", "bad experience", "not happy", "unhappy", "disappointed", "worst", "refund not"]),
    ("booking_intent", ["book", "booking", "reserve", "confirm my", "want to go", "ready to", "how do i pay", "pay now", "seats available", "availability"]),
    ("visa", ["visa", "passport", "schengen", "embassy", "immigration"]),
    ("policy", ["cancel", "cancellation", "refund", "terms", "policy", "insurance", "reschedul", "change date"]),
    ("comparison", ["compare", "comparison", " vs ", "versus", "better", "difference between", "which is"]),
    ("flights", ["flight", "airfare", "airline", " fly ", "flying", "non-stop", "nonstop"]),
    ("buses", [" bus", "buses", "volvo", "coach", "ksrtc", "rsrtc"]),
    ("trains", ["train", "railway", " rail ", "sleeper class"]),
    ("hotels", ["hotel", "resort", "where to stay", "accommodation", " stay ", " stays", "room ", "rooms", "villa", "homestay",
                "home stay", "guest house", "guesthouse", "farmstay", "farm stay", "farmhouse", "hostel", "dorm", "apartment",
                "houseboat", "b&b", "bnb", "paying guest", " pg ", "cottage", "haveli"]),
    ("price_offers", ["price", "cost", "how much", "offer", "discount", "deal", "cheap", "emi", "payment"]),
    ("itinerary", ["itinerary", "day by day", "day-by-day", "schedule", "plan for day", "what will we do", "sightseeing"]),
    ("flights_transport", ["airport", "transfer", "transport", "how do i reach", "how to reach", "how can i reach", "get to ", "how to go", "getting to",
                           "travel from", "traveling from", "travelling from", "go from", "get from", "commute from", "route from",
                           "options from"]),
    ("destination_info", ["weather", "best time", "season", "things to do", "food", "currency", "safe", "tips"]),
    ("recommendation", ["suggest", "recommend", "honeymoon", "family", "trip", "holiday", "vacation", "package", "tour", "under", "budget", "plan"]),
]

INTENT_LABELS = {
    "human_handover": "Asked for a consultant",
    "complaint": "Complaint",
    "booking_intent": "Booking intent",
    "visa": "Visa & documents",
    "policy": "Policies & cancellation",
    "comparison": "Comparison",
    "price_offers": "Price & offers",
    "itinerary": "Itinerary",
    "flights": "Flights",
    "trains": "Trains",
    "buses": "Buses",
    "hotels": "Hotels & stays",
    "flights_transport": "Getting there & transfers",
    "destination_info": "Destination info",
    "recommendation": "Recommendation",
    "general": "General / other",
}

UNANSWERED_RE = re.compile(
    r"(don'?t have (that|this|the|specific|any)? ?(detail|information|info)|not (sure|able to find)|"
    r"no information|i('m| am) (not able|unable)|couldn'?t find|don'?t know|not in (my|our) (records|data))",
    re.IGNORECASE,
)


def classify_intent(text: str) -> str:
    t = f" {text.lower()} "
    for intent, kws in INTENT_RULES:
        if any(k in t for k in kws):
            return intent
    return "general"


TRAVEL_FIELDS = ("lookup_type", "origin", "destination_place", "hotel_stars", "lookup_found")


def tag_user_turn(text: str) -> dict:
    p = parse_prefs(text)
    travel = travel_demand(text, p.not_offered)
    return {
        "intent": classify_intent(text),
        "destinations": p.destinations,
        "not_offered": p.not_offered,
        "budget": p.budget,
        "travel_month": p.month,
        "trip_type": p.trip_type,
        **{k: travel.get(k) for k in TRAVEL_FIELDS},
    }


def is_unanswered(reply: str) -> bool:
    return bool(UNANSWERED_RE.search(reply))


def handover_reason(user_tags: dict, answered: bool) -> str | None:
    """When the UI should offer the consultant form inline."""
    if user_tags["intent"] == "human_handover":
        return "customer_request"
    if user_tags["intent"] == "booking_intent":
        return "booking_intent"
    if user_tags["intent"] == "complaint":
        return "complaint"
    if user_tags["not_offered"]:
        return "destination_not_offered"
    if not answered:
        return "unanswered"
    return None


def intent_score(profile: dict, reason: str | None, has_email: bool, travellers: int | None) -> int:
    """0–100 booking propensity for the leads table."""
    score = 30
    score += {"booking_intent": 30, "customer_request": 20, "destination_not_offered": 10, "unanswered": 5, "complaint": -10}.get(reason or "", 0)
    score += 10 if profile.get("budget") else 0
    score += 10 if profile.get("travel_month") else 0
    score += 5 if profile.get("destinations") else 0
    score += 5 if travellers else 0
    score += 5 if has_email else 0
    return max(0, min(100, score))
