"""Thin client for the local Ollama server."""
import httpx

from .config import get_settings


async def list_models() -> list[str]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=5) as client:
        r = await client.get(f"{s.ollama_base_url}/api/tags")
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]


async def chat(messages: list[dict]) -> str:
    s = get_settings()
    async with httpx.AsyncClient(timeout=s.ollama_timeout_seconds) as client:
        r = await client.post(
            f"{s.ollama_base_url}/api/chat",
            json={"model": s.ollama_chat_model, "messages": messages, "stream": False, "think": False},
        )
        r.raise_for_status()
        return r.json()["message"]["content"]
