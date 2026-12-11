from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import llm

router = APIRouter(prefix="/api/chat", tags=["chat"])

SYSTEM_PROMPT = (
    "You are a friendly holiday travel advisor for an Indian travel company. "
    "Keep answers short and helpful. If you don't know something, say so."
)


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]


class ChatResponse(BaseModel):
    reply: str


@router.post("", response_model=ChatResponse)
async def chat(req: ChatRequest):
    # Placeholder: plain LLM call. RAG + package tools come next.
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + [m.model_dump() for m in req.messages]
    try:
        return ChatResponse(reply=await llm.chat(msgs))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"LLM error: {e}") from e
