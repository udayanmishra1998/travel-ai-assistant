import json
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .. import assistant, db, pricing, tagging
from ..config import get_settings
from ..knowledge.catalogue import load_packages
from ..knowledge.matcher import MONTHS

router = APIRouter(prefix="/api", tags=["chat"])

HANDOVER_TEXT = {
    "customer_request": "Sure, I'll connect you with one of our travel consultants.",
    "booking_intent": "Great choice! A travel consultant can confirm availability and book this for you.",
    "complaint": "I'm sorry about that. Let me get a consultant to look into it personally.",
    "destination_not_offered": "Our consultants can design a custom trip for you.",
    "unanswered": "A travel consultant can help with this.",
}


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    conversation_id: str = Field(min_length=8, max_length=64)
    # Send just the new customer message; history is loaded from the database.
    message: str | None = Field(default=None, min_length=1, max_length=4000)
    # Legacy: full message list. Only its last user message is used.
    messages: list[Message] | None = None


def _start_turn(req: ChatRequest) -> tuple[list[dict], dict]:
    user_text = req.message
    if user_text is None and req.messages and req.messages[-1].role == "user":
        user_text = req.messages[-1].content
    if not user_text or not user_text.strip():
        raise HTTPException(400, "A customer message is required")
    db.ensure_conversation(req.conversation_id)
    tags = tagging.tag_user_turn(user_text)
    db.add_message(req.conversation_id, "user", user_text.strip(), **tags)
    # Model context = the stored conversation, last N messages (includes this one).
    history = db.recent_messages(req.conversation_id, get_settings().history_messages)
    return [{"role": m["role"], "content": m["content"]} for m in history], tags


@router.get("/conversations/{conversation_id}")
async def conversation(conversation_id: str):
    """Stored history for restoring a chat in the UI (same window the model sees)."""
    msgs = db.recent_messages(conversation_id, get_settings().history_messages)
    priced = pricing.priced_packages(conversation_id)  # held prices for this chat
    out = []
    for m in msgs:
        item = {"role": m["role"], "content": m["content"], "id": m["id"]}
        if m["role"] == "assistant":
            item["packages"] = [priced[i] for i in m["packages"] if i in priced]
            item["sources"] = [
                {"source": s, "title": s.rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("_", " "), "category": s.split("/")[0]}
                for s in m["sources"]
            ]
            item["feedback"] = m["feedback"]
            item["results"] = m.get("results") or []
        out.append(item)
    return {"conversation_id": conversation_id, "messages": out, "lead_captured": db.has_lead(conversation_id)}


@router.post("/chat")
async def chat(req: ChatRequest):
    msgs, tags = _start_turn(req)
    try:
        result = await assistant.answer(msgs, req.conversation_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"LLM error: {e}") from e
    return _finish_turn(req, tags, result)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    """Server-sent events: {"type":"token","text":...}* then {"type":"done",...} or {"type":"error"}."""
    msgs, tags = _start_turn(req)

    async def events():
        try:
            async for kind, payload in assistant.answer_stream(msgs, req.conversation_id):
                if kind == "token":
                    yield _sse({"type": "token", "text": payload})
                elif kind == "status":
                    yield _sse({"type": "status", "text": payload})
                else:
                    yield _sse({"type": "done", **_finish_turn(req, tags, payload)})
        except Exception as e:  # noqa: BLE001
            yield _sse({"type": "error", "detail": f"LLM error: {e}"})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _finish_turn(req: ChatRequest, tags: dict, result: dict) -> dict:
    answered = not tagging.is_unanswered(result["reply"])
    # Hold the prices just shown, then report the hold on the cards.
    compared = [p for r in result.get("results", []) if r["kind"] == "compare" for p in r["packages"]]
    pricing.record_quotes(req.conversation_id, result["packages"] + compared)
    if result["packages"]:
        priced = pricing.priced_packages(req.conversation_id)
        result = {**result, "packages": [priced[p["id"]] for p in result["packages"]]}
    message_id = db.add_message(
        req.conversation_id, "assistant", result["reply"],
        packages=[p["id"] for p in result["packages"]],
        sources=[s["source"] for s in result["sources"]],
        results=result.get("results", []),
        answered=int(answered),
        web_used=int(any(s.get("category") == "web" for s in result["sources"])),
    )
    if result.get("metrics"):
        db.log_request(req.conversation_id, message_id, result["metrics"])

    reason = tagging.handover_reason(tags, answered)
    found_options = any(r["kind"] in ("flights", "trains", "buses", "stays") and r.get("items") for r in result.get("results", []))
    if reason == "destination_not_offered" and found_options:
        reason = None  # no package there, but we did show flights/trains/buses/stays they can book
    handover = None
    if reason:
        prof = db.conversation_profile(req.conversation_id)
        pkg_dest = [p["destination"] for p in result["packages"][:1]]
        handover = {
            "reason": reason,
            "message": HANDOVER_TEXT[reason],
            "prefill": {
                "destination": (tags.get("destinations") or tags.get("not_offered") or pkg_dest
                                or prof["destinations"][-1:] or [""])[0],
                "travel_month": MONTHS[prof["travel_month"] - 1].title() if prof["travel_month"] else "",
                "budget": prof["budget"],
            },
        }
    return {**result, "message_id": message_id, "intent": tags["intent"], "handover": handover}


class FeedbackRequest(BaseModel):
    value: int

    @field_validator("value")
    @classmethod
    def check(cls, v):
        if v not in (-1, 0, 1):
            raise ValueError("value must be -1, 0 or 1")
        return v


@router.post("/messages/{message_id}/feedback")
async def feedback(message_id: int, req: FeedbackRequest):
    if not db.set_feedback(message_id, req.value):
        raise HTTPException(404, "Message not found")
    return {"ok": True}


PHONE_RE = re.compile(r"^\+?[0-9][0-9 \-]{7,15}$")


class LeadRequest(BaseModel):
    conversation_id: str | None = None
    name: str = Field(min_length=2, max_length=80)
    phone: str
    email: str | None = Field(default=None, max_length=120)
    preferred_time: str | None = Field(default=None, max_length=40)
    destination: str | None = Field(default=None, max_length=120)
    travel_month: str | None = Field(default=None, max_length=40)
    travellers: int | None = Field(default=None, ge=1, le=50)
    budget: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default="customer_request", max_length=40)

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v):
        v = v.strip()
        if not PHONE_RE.match(v):
            raise ValueError("Please enter a valid phone number")
        return v

    @field_validator("email")
    @classmethod
    def valid_email(cls, v):
        if v and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v.strip()):
            raise ValueError("Please enter a valid email")
        return v.strip() if v else None


KIND_LABELS = {"flights": "flights", "trains": "trains", "buses": "buses", "stays": "stays", "visa": "visa checklist",
               "compare": "package comparison", "itinerary": "itinerary", "quote": "price quote", "web": "web search"}


def conversation_summary(conv_id: str) -> str | None:
    """Short brief for the consultant, built from what was logged per turn (no extra model call)."""
    msgs = db.recent_messages(conv_id, 40)
    if not msgs:
        return None
    prof = db.conversation_profile(conv_id)
    names = {p["id"]: p["name"] for p in load_packages()}
    shown, looked, quoted = [], [], []
    for m in msgs:
        if m["role"] != "assistant":
            continue
        for pid in m.get("packages") or []:
            if names.get(pid) and names[pid] not in shown:
                shown.append(names[pid])
        for r in m.get("results") or []:
            label = KIND_LABELS.get(r.get("kind"), r.get("kind"))
            if r.get("kind") == "quote":
                quoted.append(f"{r['package']['name']}: ₹{r['total']:,} for {r['adults']} adult(s)"
                              + (f" incl. {r['discount']['title']}" if r.get("discount") else ""))
            elif label and label not in looked:
                looked.append(label)
    questions = [m["content"].strip().replace("\n", " ")[:120] for m in msgs if m["role"] == "user"][-4:]
    parts = []
    if prof["destinations"]:
        parts.append("Interested in: " + ", ".join(prof["destinations"]))
    prefs = [x for x in (prof.get("trip_type"), MONTHS[prof["travel_month"] - 1].title() if prof.get("travel_month") else None,
                         f"budget ₹{prof['budget']:,} pp" if prof.get("budget") else None) if x]
    if prefs:
        parts.append("Preferences: " + ", ".join(prefs))
    if shown:
        parts.append("Packages shown: " + ", ".join(shown[:5]))
    if quoted:
        parts.append("Quotes: " + "; ".join(quoted[-3:]))
    if looked:
        parts.append("Also looked at: " + ", ".join(looked))
    parts.append(f"{sum(m['role'] == 'user' for m in msgs)} messages. Recent questions: " + " | ".join(questions))
    return "\n".join(parts)


@router.post("/leads")
async def create_lead(req: LeadRequest):
    prof = db.conversation_profile(req.conversation_id) if req.conversation_id else {}
    data = req.model_dump()
    if not data["budget"] and prof.get("budget"):
        data["budget"] = prof["budget"]
    score = tagging.intent_score({**prof, "budget": data["budget"]}, req.reason, bool(req.email), req.travellers)
    data["summary"] = conversation_summary(req.conversation_id) if req.conversation_id else None
    lead_id = db.add_lead(**data, intent_score=score)
    return {"id": lead_id, "intent_score": score}


@router.get("/packages")
async def packages():
    return list(pricing.priced_packages().values())
