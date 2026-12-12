"""SQLite storage for conversations, messages and leads (stdlib only)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL DEFAULT 'web',
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    role TEXT NOT NULL,                 -- user | assistant
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    intent TEXT,                        -- user turns
    destinations TEXT,                  -- JSON list, user turns
    not_offered TEXT,                   -- JSON list, user turns
    budget INTEGER,
    travel_month INTEGER,
    trip_type TEXT,
    packages TEXT,                      -- JSON list of package ids, assistant turns
    sources TEXT,                       -- JSON list of sources, assistant turns
    answered INTEGER,                   -- assistant turns: 0 = could not answer
    feedback INTEGER                    -- assistant turns: 1 up, -1 down
);
CREATE INDEX IF NOT EXISTS ix_messages_conv ON messages(conversation_id);
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    preferred_time TEXT,
    destination TEXT,
    travel_month TEXT,
    travellers INTEGER,
    budget INTEGER,
    notes TEXT,
    reason TEXT,                        -- why handover happened
    intent_score INTEGER,
    status TEXT NOT NULL DEFAULT 'new', -- new | contacted | converted | lost
    created_at TEXT NOT NULL
);
-- Demand-based pricing: one live adjustment per package, the same for every customer.
CREATE TABLE IF NOT EXISTS price_rules (
    package_id TEXT PRIMARY KEY,
    adjustment_pct REAL NOT NULL DEFAULT 0,  -- 0..MAX_UP_PCT, never below the base price
    reason TEXT,
    updated_at TEXT NOT NULL
);
-- Audit trail of every approve / dismiss / reset decision.
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    package_id TEXT NOT NULL,
    action TEXT NOT NULL,                    -- approved | dismissed
    old_pct REAL NOT NULL,
    new_pct REAL NOT NULL,
    base_price INTEGER NOT NULL,
    new_price INTEGER NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL
);
-- Price shown to a conversation, held so asking again never raises it.
CREATE TABLE IF NOT EXISTS price_quotes (
    conversation_id TEXT NOT NULL,
    package_id TEXT NOT NULL,
    price INTEGER NOT NULL,
    quoted_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY (conversation_id, package_id)
);
-- Content governance: one row per indexed document. Only 'approved' documents are searchable.
CREATE TABLE IF NOT EXISTS documents (
    source TEXT PRIMARY KEY,                 -- path under data/, e.g. policies/refund_policy.pdf
    title TEXT,
    category TEXT,
    status TEXT NOT NULL DEFAULT 'draft',    -- draft | approved | retired
    version INTEGER NOT NULL DEFAULT 1,      -- +1 each time the file changes
    chunks INTEGER NOT NULL DEFAULT 0,
    file_updated_at TEXT,                    -- when the file content last changed (as seen by the indexer)
    status_changed_at TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS document_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    event TEXT NOT NULL,                     -- added | changed | removed | approved | draft | retired
    version INTEGER,
    created_at TEXT NOT NULL
);
-- One row per chat request: how long it took and how many tokens the model used.
CREATE TABLE IF NOT EXISTS request_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT,
    message_id INTEGER,
    path TEXT,                               -- canned | instant | model
    prep_ms INTEGER,                         -- retrieval + lookups before the model starts
    first_token_ms INTEGER,                  -- streaming only
    total_ms INTEGER,
    prompt_tokens INTEGER,
    output_tokens INTEGER,
    prompt_eval_ms INTEGER,                  -- model time reading the prompt
    eval_ms INTEGER,                         -- model time writing the answer
    prompt_chars INTEGER,
    model TEXT,
    created_at TEXT NOT NULL
);
-- Admin-editable settings (e.g. cost per contact used for the savings estimate).
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    path = get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# Columns added after the first release; added in place so existing databases keep their data.
MIGRATIONS = {
    "messages": {
        "lookup_type": "TEXT",        # user turns: flight | train | hotel | flight,train
        "origin": "TEXT",             # departure city, e.g. Delhi
        "destination_place": "TEXT",  # route / hotel destination, e.g. Bali, Santorini, Japan
        "hotel_stars": "INTEGER",
        "lookup_found": "INTEGER",    # 1 = our data had matching rows, 0 = unmet demand
        "web_used": "INTEGER",        # assistant turns: answered with web search results
        "results": "TEXT",            # assistant turns: JSON structured cards (flights, stays, visa, ...)
    },
    "leads": {
        "summary": "TEXT",            # conversation summary for the consultant, built from the chat's tags
    }
}


def init():
    with connect() as c:
        c.executescript(SCHEMA)
        for table, cols in MIGRATIONS.items():
            have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        c.execute("CREATE INDEX IF NOT EXISTS ix_messages_created ON messages(created_at)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_messages_lookup ON messages(lookup_type, created_at)")


def ensure_conversation(conv_id: str, channel: str = "web"):
    with connect() as c:
        ts = now()
        c.execute(
            "INSERT INTO conversations(id, channel, started_at, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at",
            (conv_id, channel, ts, ts),
        )


def add_message(conv_id: str, role: str, content: str, **fields) -> int:
    for k in ("destinations", "not_offered", "packages", "sources", "results"):
        if k in fields and fields[k] is not None:
            fields[k] = json.dumps(fields[k])
    cols = ["conversation_id", "role", "content", "created_at", *fields]
    vals = [conv_id, role, content, now(), *fields.values()]
    with connect() as c:
        cur = c.execute(f"INSERT INTO messages({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
        return cur.lastrowid


def recent_messages(conv_id: str, limit: int = 20) -> list[dict]:
    """Last `limit` messages of a conversation, oldest first."""
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM (SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (conv_id, limit),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("destinations", "not_offered", "packages", "sources", "results"):
            d[k] = json.loads(d[k]) if d.get(k) else []
        out.append(d)
    return out


def has_lead(conv_id: str) -> bool:
    with connect() as c:
        return c.execute("SELECT 1 FROM leads WHERE conversation_id=? LIMIT 1", (conv_id,)).fetchone() is not None


def set_feedback(message_id: int, value: int) -> bool:
    with connect() as c:
        cur = c.execute("UPDATE messages SET feedback=? WHERE id=? AND role='assistant'", (value, message_id))
        return cur.rowcount > 0


def conversation_profile(conv_id: str) -> dict:
    """Latest known travel preferences in a conversation, used to prefill the lead form."""
    with connect() as c:
        rows = c.execute(
            "SELECT destinations, not_offered, budget, travel_month, trip_type FROM messages "
            "WHERE conversation_id=? AND role='user' ORDER BY id",
            (conv_id,),
        ).fetchall()
    prof: dict = {"destinations": [], "budget": None, "travel_month": None, "trip_type": None}
    for r in rows:
        for d in json.loads(r["destinations"] or "[]") + json.loads(r["not_offered"] or "[]"):
            if d not in prof["destinations"]:
                prof["destinations"].append(d)
        for k in ("budget", "travel_month", "trip_type"):
            if r[k]:
                prof[k] = r[k]
    return prof


def add_lead(**fields) -> int:
    fields["created_at"] = now()
    cols = list(fields)
    with connect() as c:
        cur = c.execute(f"INSERT INTO leads({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(fields.values()))
        return cur.lastrowid


def list_leads(limit: int = 200) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM leads ORDER BY id DESC LIMIT ?", (limit,))]


def log_request(conversation_id: str, message_id: int | None, m: dict) -> None:
    cols = ("path", "prep_ms", "first_token_ms", "total_ms", "prompt_tokens", "output_tokens", "prompt_eval_ms",
            "eval_ms", "prompt_chars", "model")
    with connect() as c:
        c.execute(f"INSERT INTO request_log(conversation_id, message_id, {', '.join(cols)}, created_at) "
                  f"VALUES (?, ?, {', '.join('?' * len(cols))}, ?)",
                  (conversation_id, message_id, *[m.get(k) for k in cols], now()))


def get_setting(key: str, default: str) -> str:
    with connect() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at", (key, value, now()))
