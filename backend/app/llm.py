"""Thin client for the local Ollama server."""
import httpx

from .config import get_settings


async def list_models() -> list[str]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=5) as client:
        r = await client.get(f"{s.ollama_base_url}/api/tags")
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]


def _has_model(models: list[str], name: str) -> bool:
    return any(m == name or m.split(":")[0] == name.split(":")[0] for m in models)


async def embed_model_available() -> bool:
    try:
        return _has_model(await list_models(), get_settings().ollama_embed_model)
    except Exception:  # noqa: BLE001
        return False


async def embed(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=s.ollama_timeout_seconds) as client:
        r = await client.post(f"{s.ollama_base_url}/api/embed", json={"model": s.ollama_embed_model, "input": texts})
        r.raise_for_status()
        return r.json()["embeddings"]


async def chat(messages: list[dict], temperature: float = 0.3) -> str:
    s = get_settings()
    async with httpx.AsyncClient(timeout=s.ollama_timeout_seconds) as client:
        r = await client.post(
            f"{s.ollama_base_url}/api/chat",
            json={
                "model": s.ollama_chat_model,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"temperature": temperature, "num_ctx": 8192},
            },
        )
        r.raise_for_status()
        return r.json()["message"]["content"]
