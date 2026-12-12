"""Content governance: document status (draft / approved / retired) and versions.

Only approved documents are retrievable. Existing documents are approved when governance
first starts; files added later arrive as drafts until someone approves them on /admin.
A changed file keeps its status and gets a new version number. Status changes and file
changes are recorded in document_history.

Scope: this governs the text documents the assistant searches (brochures, FAQs, policies,
guides, visa notes, offers, itineraries). Structured tables read directly by code
(package prices, schedules, the offers sheet used for quotes) are not gated here.
"""
from __future__ import annotations

from . import db

STATUSES = ("draft", "approved", "retired")


def _log(c, source: str, event: str, version: int | None) -> None:
    c.execute("INSERT INTO document_history(source, event, version, created_at) VALUES (?,?,?,?)",
              (source, event, version, db.now()))


def approved_sources() -> set[str] | None:
    """Sources search may use. None = governance not set up yet (nothing tracked), so don't filter."""
    with db.connect() as c:
        rows = c.execute("SELECT source, status FROM documents").fetchall()
    if not rows:
        return None
    return {r["source"] for r in rows if r["status"] == "approved"}


def record_index(docs: dict[str, dict], changed: set[str], removed: set[str]) -> None:
    """Called by the indexer. docs: source -> {title, category, chunks} for every indexed file."""
    with db.connect() as c:
        known = {r["source"]: dict(r) for r in c.execute("SELECT * FROM documents")}
        first_run = not known
        for src, d in docs.items():
            if src not in known:
                status = "approved" if first_run else "draft"
                c.execute("INSERT INTO documents(source, title, category, status, version, chunks, file_updated_at, "
                          "status_changed_at, note) VALUES (?,?,?,?,?,?,?,?,?)",
                          (src, d["title"], d["category"], status, 1, d["chunks"], db.now(), db.now(),
                           "existing content, approved at setup" if first_run else "new file: needs approval"))
                _log(c, src, "added", 1)
            elif src in changed:
                v = known[src]["version"] + 1
                c.execute("UPDATE documents SET version=?, chunks=?, title=?, file_updated_at=?, "
                          "status=CASE WHEN status='retired' THEN 'retired' ELSE status END WHERE source=?",
                          (v, d["chunks"], d["title"], db.now(), src))
                _log(c, src, "changed", v)
            else:
                c.execute("UPDATE documents SET chunks=? WHERE source=?", (d["chunks"], src))
        for src in removed:
            if src in known and known[src]["status"] != "retired":
                c.execute("UPDATE documents SET status='retired', status_changed_at=?, note=? WHERE source=?",
                          (db.now(), "file removed from data/", src))
                _log(c, src, "removed", known[src]["version"])


def set_status(source: str, status: str) -> dict | None:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    with db.connect() as c:
        row = c.execute("SELECT * FROM documents WHERE source=?", (source,)).fetchone()
        if not row:
            return None
        if row["status"] != status:
            c.execute("UPDATE documents SET status=?, status_changed_at=?, note=NULL WHERE source=?", (status, db.now(), source))
            _log(c, source, status, row["version"])
        return dict(c.execute("SELECT * FROM documents WHERE source=?", (source,)).fetchone())


def list_documents() -> dict:
    with db.connect() as c:
        docs = [dict(r) for r in c.execute("SELECT * FROM documents ORDER BY category, source")]
        hist = [dict(r) for r in c.execute("SELECT * FROM document_history ORDER BY id DESC LIMIT 30")]
    return {"documents": docs, "history": hist}
