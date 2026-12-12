"""Keep answers in step with data/ while the server runs.

- Structured files (package prices, offers, visa table, schedules, itineraries, photos) are read
  through in-memory caches; `refresh_structured()` clears them when any of those files changes,
  so a price edit in packages_master.csv shows in the next answer.
- `sync_index()` re-indexes only documents that were added, changed or removed (embedding just
  their chunks), keeps the rest, saves the index and records versions for governance.
A background task runs both every few seconds (see main.py).
"""
from __future__ import annotations

import asyncio
import logging

import numpy as np

from . import governance, llm
from .config import get_settings
from .knowledge import catalogue, matcher, photos, quotes, rich, schedules
from .knowledge.index import Chunk, Index, chunk_docs
from .knowledge.loaders import indexable_files, load_file

log = logging.getLogger("sync")

STRUCTURED = ["packages/packages_master.csv", "promotions/current_offers.xlsx", "visa/visa_requirements.csv",
              "flights/flight_schedules.csv", "trains/train_schedules.csv", "buses/bus_schedules.csv",
              "hotels/hotels.csv", "media/photos/photos.json", "itineraries"]
CACHES = [catalogue.load_packages, quotes.promotions, rich._visa_rows, rich.itinerary, schedules._load, photos._photos]
_signature: tuple | None = None


def _mtimes(rel: str) -> list[float]:
    p = get_settings().data_dir / rel
    if p.is_dir():
        return sorted(f.stat().st_mtime for f in p.rglob("*") if f.is_file())
    return [p.stat().st_mtime] if p.exists() else [0.0]


def refresh_structured() -> bool:
    """Clear cached tables if any structured file changed since the last check. Returns True if reloaded."""
    global _signature
    sig = tuple(t for rel in STRUCTURED for t in _mtimes(rel))
    if _signature is None:
        _signature = sig
        return False
    if sig == _signature:
        return False
    _signature = sig
    for fn in CACHES:
        fn.cache_clear()
    if hasattr(matcher, "_destination_terms") and hasattr(matcher._destination_terms, "cache_clear"):
        matcher._destination_terms.cache_clear()
    log.info("structured data changed: caches reloaded")
    return True


async def _embed(texts: list[str]) -> np.ndarray | None:
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    if not await llm.embed_model_available():
        return None
    vecs = []
    for i in range(0, len(texts), 32):
        vecs += await llm.embed(["search_document: " + t for t in texts[i:i + 32]])
    return np.array(vecs, dtype=np.float32)


async def sync_index(index: Index | None) -> tuple[Index | None, dict]:
    """Re-index added/changed files, drop removed ones. Returns (index, {added, changed, removed})."""
    s = get_settings()
    files = indexable_files(s.data_dir)
    mtimes = {rel: p.stat().st_mtime for rel, p in files.items()}
    old = index.files if index else {}
    if index is not None and not old:  # index built before file tracking: adopt current files as the baseline
        index.files = dict(mtimes)
        index.save()
        old = index.files
    added = {r for r in mtimes if r not in old}
    changed = {r for r in mtimes if r in old and mtimes[r] != old[r]}
    removed = {r for r in old if r not in mtimes}
    report = {"added": sorted(added), "changed": sorted(changed), "removed": sorted(removed)}
    if index is not None and not (added or changed or removed):
        if governance.approved_sources() is None:  # first run: register existing documents as approved
            _record(index, set(), set())
        return index, report

    redo = added | changed
    keep = [(c, i) for i, c in enumerate(index.chunks if index else []) if c.source not in redo | removed]
    docs = [d for r in sorted(redo) if (d := load_file(files[r], r))]
    new_chunks = chunk_docs(docs)
    new_vecs = await _embed([c.text for c in new_chunks])

    chunks = [Chunk(n, c.source, c.category, c.title, c.text) for n, (c, _) in enumerate(keep)]
    chunks += [Chunk(len(chunks) + n, c.source, c.category, c.title, c.text) for n, c in enumerate(new_chunks)]
    vectors = None
    old_vecs = index.vectors if index else None
    if new_vecs is not None and (old_vecs is not None or not keep):
        kept = old_vecs[[i for _, i in keep]] if keep and old_vecs is not None else np.zeros((0, new_vecs.shape[1] if new_vecs.size else 768), np.float32)
        vectors = np.vstack([kept, new_vecs]) if new_vecs.size else kept
    new_index = Index(chunks, vectors, s.ollama_embed_model if vectors is not None else None, mtimes)
    new_index.save()
    _record(new_index, changed, removed)
    log.info("index updated: %s", report)
    return new_index, report


def _record(index: Index, changed: set[str], removed: set[str]) -> None:
    docs: dict[str, dict] = {}
    for c in index.chunks:
        d = docs.setdefault(c.source, {"title": c.title, "category": c.category, "chunks": 0})
        d["chunks"] += 1
    governance.record_index(docs, changed, removed)


async def watch(interval: float = 5.0) -> None:
    """Background loop: reload structured data and re-index changed documents."""
    from . import assistant
    while True:
        try:
            refresh_structured()
            new_index, report = await sync_index(assistant.get_index())
            if any(report.values()):
                assistant.set_index(new_index)
        except Exception as e:  # noqa: BLE001  keep watching; a half-written file is retried next tick
            log.warning("sync failed: %s", e)
        await asyncio.sleep(interval)
