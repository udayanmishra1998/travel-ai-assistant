import json
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .. import assistant, db, tagging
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
    messages: list[Message]


def _start_turn(req: ChatRequest) -> tuple[list[dict], dict]:
    msgs = [m.model_dump() for m in req.messages]
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(400, "Last message must be from the user")
    user_text = msgs[-1]["content"]
    db.ensure_conversation(req.conversation_id)
    tags = tagging.tag_user_turn(user_text)
    db.add_message(req.conversation_id, "user", user_text, **tags)
    return msgs, tags


@router.post("/chat")
async def chat(req: ChatRequest):
    msgs, tags = _start_turn(req)
    try:
        result = await assistant.answer(msgs)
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
            async for kind, payload in assistant.answer_stream(msgs):
                if kind == "token":
                    yield _sse({"type": "token", "text": payload})
                else:
                    yield _sse({"type": "done", **_finish_turn(req, tags, payload)})
        except Exception as e:  # noqa: BLE001
            yield _sse({"type": "error", "detail": f"LLM error: {e}"})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _finish_turn(req: ChatRequest, tags: dict, result: dict) -> dict:
    answered = not tagging.is_unanswered(result["reply"])
    message_id = db.add_message(
        req.conversation_id, "assistant", result["reply"],
        packages=[p["id"] for p in result["packages"]],
        sources=[s["source"] for s in result["sources"]],
        answered=int(answered),
    )

    reason = tagging.handover_reason(tags, answered)
    handover = None
    if reason:
        prof = db.conversation_profile(req.conversation_id)
        pkg_dest = [p["destination"] for p in result["packages"][:1]]
        handover = {
            "reason": reason,
            "message": HANDOVER_TEXT[reason],
            "prefill": {
                "destination": ", ".join(prof["destinations"] or pkg_dest),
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


@router.post("/leads")
async def create_lead(req: LeadRequest):
    prof = db.conversation_profile(req.conversation_id) if req.conversation_id else {}
    data = req.model_dump()
    if not data["budget"] and prof.get("budget"):
        data["budget"] = prof["budget"]
    score = tagging.intent_score({**prof, "budget": data["budget"]}, req.reason, bool(req.email), req.travellers)
    lead_id = db.add_lead(**data, intent_score=score)
    return {"id": lead_id, "intent_score": score}


@router.get("/packages")
async def packages():
    return load_packages()
