from fastapi import APIRouter

from .. import llm
from ..config import get_settings

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health():
    s = get_settings()
    try:
        models = await llm.list_models()
        ollama = {"reachable": True, "models": models}
    except Exception as e:  # noqa: BLE001
        ollama = {"reachable": False, "error": str(e)}
    return {
        "status": "ok",
        "chat_model": s.ollama_chat_model,
        "embed_model": s.ollama_embed_model,
        "ollama": ollama,
    }
