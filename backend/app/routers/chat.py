from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import assistant
from ..knowledge.catalogue import load_packages

router = APIRouter(prefix="/api", tags=["chat"])


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]


@router.post("/chat")
async def chat(req: ChatRequest):
    try:
        return await assistant.answer([m.model_dump() for m in req.messages])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"LLM error: {e}") from e


@router.get("/packages")
async def packages():
    return load_packages()
