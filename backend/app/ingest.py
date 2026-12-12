"""Build the search index from data/.  Run:  .venv/bin/python -m app.ingest"""
import asyncio
from collections import Counter

import numpy as np

from . import llm
from .config import get_settings
from .knowledge.index import Index, chunk_docs
from .knowledge.loaders import load_documents


async def build() -> Index:
    s = get_settings()
    docs = load_documents(s.data_dir)
    chunks = chunk_docs(docs)
    print(f"Loaded {len(docs)} documents -> {len(chunks)} chunks")
    for cat, n in sorted(Counter(c.category for c in chunks).items()):
        print(f"  {cat:<13} {n}")

    vectors, model = None, None
    if await llm.embed_model_available():
        print(f"Embedding with {s.ollama_embed_model}...")
        vecs = []
        for i in range(0, len(chunks), 32):
            # nomic-embed-text is trained with task prefixes: documents and queries are embedded differently
            vecs += await llm.embed(["search_document: " + c.text for c in chunks[i:i + 32]])
        vectors, model = np.array(vecs, dtype=np.float32), s.ollama_embed_model
    else:
        print(f"Embedding model '{s.ollama_embed_model}' not found in Ollama: keyword search only.")
        print(f"  To enable semantic search: ollama pull {s.ollama_embed_model}  then re-run ingest.")

    files = {d.source: (s.data_dir / d.source).stat().st_mtime for d in docs}
    index = Index(chunks, vectors, model, files)
    index.save()
    from .sync import _record
    _record(index, set(), set())  # register documents for governance (existing ones are approved on first run)
    print(f"Saved index to {s.vector_dir}")
    return index


if __name__ == "__main__":
    asyncio.run(build())
