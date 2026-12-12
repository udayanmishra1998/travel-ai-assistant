"""Thin client for the local Ollama server."""
import json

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


def _chat_body(messages: list[dict], temperature: float, stream: bool) -> dict:
    s = get_settings()
    return {
        "model": s.ollama_chat_model,
        "messages": messages,
        "stream": stream,
        "think": False,
        "options": {"temperature": temperature, "num_ctx": 8192},
    }


def _stats(data: dict, stats: dict | None) -> None:
    """Copy Ollama's token counts and timings (nanoseconds) from the final response into `stats`."""
    if stats is None:
        return
    stats.update({
        "model": data.get("model"),
        "prompt_tokens": data.get("prompt_eval_count"),
        "output_tokens": data.get("eval_count"),
        "prompt_eval_ms": round((data.get("prompt_eval_duration") or 0) / 1e6),
        "eval_ms": round((data.get("eval_duration") or 0) / 1e6),
        "load_ms": round((data.get("load_duration") or 0) / 1e6),
    })


async def chat(messages: list[dict], temperature: float = 0.3, stats: dict | None = None) -> str:
    s = get_settings()
    async with httpx.AsyncClient(timeout=s.ollama_timeout_seconds) as client:
        r = await client.post(f"{s.ollama_base_url}/api/chat", json=_chat_body(messages, temperature, False))
        r.raise_for_status()
        data = r.json()
        _stats(data, stats)
        return data["message"]["content"]


async def chat_stream(messages: list[dict], temperature: float = 0.3, stats: dict | None = None):
    """Yield content tokens as Ollama generates them (NDJSON stream)."""
    s = get_settings()
    async with httpx.AsyncClient(timeout=s.ollama_timeout_seconds) as client:
        async with client.stream("POST", f"{s.ollama_base_url}/api/chat", json=_chat_body(messages, temperature, True)) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                if err := data.get("error"):
                    raise RuntimeError(err)
                if token := data.get("message", {}).get("content"):
                    yield token
                if data.get("done"):
                    _stats(data, stats)
                    break
