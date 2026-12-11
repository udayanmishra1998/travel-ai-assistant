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
    from ..assistant import get_index

    ix = get_index()
    return {
        "status": "ok",
        "index": {"chunks": len(ix.chunks), "search": "hybrid" if ix.vectors is not None else "keyword"} if ix else None,
        "chat_model": s.ollama_chat_model,
        "embed_model": s.ollama_embed_model,
        "ollama": ollama,
    }
