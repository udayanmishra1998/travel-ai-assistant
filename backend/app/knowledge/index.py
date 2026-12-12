"""Local search index: text chunks + optional Ollama embeddings, stored on disk.

Search is hybrid: BM25 keyword scores, blended with cosine similarity when an
embedding model is available. Without embeddings it falls back to keywords only.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass

import numpy as np

from ..config import get_settings
from .loaders import Doc

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOP = set("the a an and or of to in for on with is are be by at as it this that from your you i we our can do does what which how".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP]


@dataclass
class Chunk:
    id: int
    source: str
    category: str
    title: str
    text: str


def chunk_docs(docs: list[Doc], max_chars: int = 1200, overlap: int = 150) -> list[Chunk]:
    chunks: list[Chunk] = []
    for d in docs:
        lines, buf = d.text.splitlines(), ""
        pieces = []
        for line in lines:
            if len(buf) + len(line) + 1 > max_chars and buf:
                pieces.append(buf)
                buf = buf[-overlap:]
            buf += line + "\n"
        if buf.strip():
            pieces.append(buf)
        for p in pieces:
            # Prefix the title so every chunk says what it belongs to.
            chunks.append(Chunk(len(chunks), d.source, d.category, d.title, f"[{d.title}]\n{p.strip()}"))
    return chunks


class Index:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray | None, embed_model: str | None,
                 files: dict[str, float] | None = None):
        self.chunks = chunks
        self.files = files or {}  # source -> mtime when indexed, so only changed files are re-indexed
        self.vectors = vectors
        self.embed_model = embed_model
        self._tokens = [tokenize(c.text) for c in chunks]
        self._df = Counter(t for toks in self._tokens for t in set(toks))
        self._avgdl = sum(map(len, self._tokens)) / max(len(self._tokens), 1)

    # ---------- persistence ----------
    @staticmethod
    def _paths():
        d = get_settings().vector_dir
        d.mkdir(parents=True, exist_ok=True)
        return d / "chunks.json", d / "vectors.npy"

    def save(self):
        meta, vec = self._paths()
        meta.write_text(json.dumps({"embed_model": self.embed_model, "files": self.files,
                                    "chunks": [asdict(c) for c in self.chunks]}))
        if self.vectors is not None:
            np.save(vec, self.vectors)
        elif vec.exists():
            vec.unlink()

    @classmethod
    def load(cls) -> "Index | None":
        meta, vec = cls._paths()
        if not meta.exists():
            return None
        data = json.loads(meta.read_text())
        vectors = np.load(vec) if vec.exists() else None
        return cls([Chunk(**c) for c in data["chunks"]], vectors, data.get("embed_model"), data.get("files"))

    # ---------- search ----------
    def _bm25(self, query: str, k1=1.5, b=0.75) -> np.ndarray:
        q = tokenize(query)
        n = len(self.chunks)
        scores = np.zeros(n)
        for i, toks in enumerate(self._tokens):
            tf = Counter(toks)
            for t in q:
                if t in tf:
                    idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
                    scores[i] += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(toks) / self._avgdl))
        return scores

    def search(self, query: str, query_vec: np.ndarray | None = None, k: int = 5,
               allowed: set[str] | None = None) -> list[tuple[Chunk, float]]:
        """Top-k chunks; `allowed` limits results to those sources (approved content only)."""
        kw = self._bm25(query)
        if kw.max() > 0:
            kw = kw / kw.max()
        score = kw
        if query_vec is not None and self.vectors is not None:
            v = self.vectors / (np.linalg.norm(self.vectors, axis=1, keepdims=True) + 1e-9)
            cos = v @ (query_vec / (np.linalg.norm(query_vec) + 1e-9))
            score = 0.35 * kw + 0.65 * cos
        if allowed is not None:
            score = np.where([c.source in allowed for c in self.chunks], score, 0.0)
        top = np.argsort(-score)[:k]
        return [(self.chunks[i], float(score[i])) for i in top if score[i] > 0]
