"""Demand-based package pricing, approved by a person.

Principles (see README, "Demand-based pricing"):
- A price depends on aggregate demand for the package across all customers,
  never on what one customer did. Everyone sees the same live price.
- The engine only *suggests* changes; nothing reaches customers until an admin
  approves it on /admin. Every decision is logged in price_history.
- Guardrails: never below the base (catalogue) price, at most +MAX_UP_PCT,
  changes in steps of STEP_PCT.
- A price shown in a conversation is held for HOLD_HOURS: asking again or coming
  back later never raises it, and if the live price drops they get the lower one.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import db
from .knowledge.catalogue import get_package, load_packages, packages_for_destination

WINDOW_DAYS = 14        # demand window, compared with the 14 days before it
MAX_UP_PCT = 15         # cap over base price
STEP_PCT = 5            # suggestions move in 5% steps
MIN_ENQUIRIES = 8       # below this, demand is too thin to raise a price
HOLD_HOURS = 48         # how long a quoted price is held for a conversation
DISMISS_DAYS = 7        # a dismissed suggestion stays hidden this long


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def round_price(v: float) -> int:
    return int(round(v / 100.0) * 100)


# ---------------- live prices ----------------

def adjustments() -> dict[str, float]:
    with db.connect() as c:
        return {r["package_id"]: r["adjustment_pct"] for r in c.execute("SELECT package_id, adjustment_pct FROM price_rules")}


def _held(conversation_id: str | None) -> dict[str, dict]:
    if not conversation_id:
        return {}
    with db.connect() as c:
        rows = c.execute("SELECT package_id, price, expires_at FROM price_quotes WHERE conversation_id=? AND expires_at > ?",
                         (conversation_id, _iso(_now()))).fetchall()
    return {r["package_id"]: dict(r) for r in rows}


def priced_packages(conversation_id: str | None = None) -> dict[str, dict]:
    """Every package with the price this customer should see, keyed by id.

    Adds base_price, price_change_pct (live adjustment) and held_until (if a held
    quote applies). `price` is what to quote.
    """
    from . import sync
    sync.refresh_structured()  # pick up a saved edit to packages_master.csv immediately
    adj, held = adjustments(), _held(conversation_id)
    out = {}
    for p in load_packages():
        pct = adj.get(p["id"], 0.0)
        live = round_price(p["price"] * (1 + pct / 100))
        h = held.get(p["id"])
        price = min(live, h["price"]) if h else live
        out[p["id"]] = {**p, "base_price": p["price"], "price": price, "price_change_pct": pct,
                        "held_until": h["expires_at"] if h and h["price"] <= live else None}
    return out


def price_map(conversation_id: str | None = None) -> dict[str, int]:
    return {pid: p["price"] for pid, p in priced_packages(conversation_id).items()}


def record_quotes(conversation_id: str, packages: list[dict]) -> None:
    """Hold the prices just shown. An active hold is kept (or lowered), never raised."""
    if not packages:
        return
    now = _now()
    held = _held(conversation_id)
    with db.connect() as c:
        for p in packages:
            h = held.get(p["id"])
            if h:
                if p["price"] < h["price"]:
                    c.execute("UPDATE price_quotes SET price=? WHERE conversation_id=? AND package_id=?",
                              (p["price"], conversation_id, p["id"]))
                continue
            c.execute(
                "INSERT OR REPLACE INTO price_quotes(conversation_id, package_id, price, quoted_at, expires_at) VALUES (?,?,?,?,?)",
                (conversation_id, p["id"], p["price"], _iso(now), _iso(now + timedelta(hours=HOLD_HOURS))),
            )


# ---------------- demand and suggestions ----------------

def _demand(c) -> dict[str, dict]:
    """Per package: distinct conversations showing interest now vs the previous window, plus leads and booking intent."""
    now = _now()
    cur_start, prev_start = _iso(now - timedelta(days=WINDOW_DAYS)), _iso(now - timedelta(days=2 * WINDOW_DAYS))
    dest_cache: dict[str, list[str]] = {}

    def pids_for(dest: str) -> list[str]:
        if dest not in dest_cache:
            dest_cache[dest] = [p["id"] for p in packages_for_destination(dest)] if dest.strip() else []
        return dest_cache[dest]

    convs: dict[str, dict[str, set]] = defaultdict(lambda: {"cur": set(), "prev": set(), "booking": set()})
    rows = c.execute("SELECT conversation_id, role, destinations, packages, intent, created_at FROM messages WHERE created_at >= ?",
                     (prev_start,)).fetchall()
    conv_pids: dict[str, set] = defaultdict(set)
    for r in rows:
        pids: set[str] = set()
        if r["role"] == "assistant" and r["packages"]:
            pids |= set(json.loads(r["packages"]))
        if r["role"] == "user" and r["destinations"]:
            for d in json.loads(r["destinations"]):
                pids |= set(pids_for(d))
        bucket = "cur" if r["created_at"] >= cur_start else "prev"
        for pid in pids:
            convs[pid][bucket].add(r["conversation_id"])
        conv_pids[r["conversation_id"]] |= pids
    for r in rows:
        if r["role"] == "user" and r["intent"] == "booking_intent" and r["created_at"] >= cur_start:
            for pid in conv_pids[r["conversation_id"]]:
                convs[pid]["booking"].add(r["conversation_id"])

    leads: dict[str, int] = defaultdict(int)
    for r in c.execute("SELECT destination FROM leads WHERE created_at >= ?", (cur_start,)):
        for part in (r["destination"] or "").split(","):
            for pid in pids_for(part.strip()):
                leads[pid] += 1

    return {pid: {"enquiries": len(v["cur"]), "previous": len(v["prev"]), "booking_intent": len(v["booking"]), "leads": leads[pid]}
            for pid, v in convs.items()}


def _target(d: dict, current: float) -> tuple[float, str]:
    """Rule-based target adjustment and the reason for it."""
    cur, prev = d["enquiries"], d["previous"]
    growth = (cur - prev) / prev * 100 if prev else (100.0 if cur else 0.0)
    strong = d["leads"] >= 3 or d["booking_intent"] >= 2
    if cur >= MIN_ENQUIRIES and growth >= 100 and strong:
        target, why = 15, f"enquiries up {growth:.0f}% with {d['leads']} leads and {d['booking_intent']} booking requests"
    elif cur >= MIN_ENQUIRIES and growth >= 75:
        target, why = 10, f"enquiries up {growth:.0f}% ({prev} → {cur} chats)"
    elif cur >= MIN_ENQUIRIES and growth >= 40:
        target, why = 5, f"enquiries up {growth:.0f}% ({prev} → {cur} chats)"
    elif current > 0 and (growth <= -20 or cur < MIN_ENQUIRIES):
        return max(0.0, current - STEP_PCT), f"demand cooled: enquiries {prev} → {cur} chats"
    else:
        return current, "demand steady"
    # Raise at most two steps at a time, never above the cap, and never lower a price while demand is still rising.
    return max(current, min(float(target), current + 2 * STEP_PCT, MAX_UP_PCT)), why


def overview() -> dict:
    """Everything the admin pricing panel needs."""
    adj = adjustments()
    with db.connect() as c:
        demand = _demand(c)
        cutoff = _iso(_now() - timedelta(days=DISMISS_DAYS))
        dismissed = {(r["package_id"], r["new_pct"]) for r in c.execute(
            "SELECT package_id, new_pct FROM price_history WHERE action='dismissed' AND created_at >= ?", (cutoff,))}
        history = [dict(r) for r in c.execute("SELECT * FROM price_history ORDER BY id DESC LIMIT 20")]
        holds = c.execute("SELECT COUNT(*) FROM price_quotes WHERE expires_at > ?", (_iso(_now()),)).fetchone()[0]

    rows = []
    for p in load_packages():
        d = demand.get(p["id"], {"enquiries": 0, "previous": 0, "booking_intent": 0, "leads": 0})
        current = adj.get(p["id"], 0.0)
        target, why = _target(d, current)
        suggestion = None
        if target != current and (p["id"], target) not in dismissed:
            suggestion = {"pct": target, "price": round_price(p["price"] * (1 + target / 100)), "reason": why}
        growth = round((d["enquiries"] - d["previous"]) / d["previous"] * 100, 1) if d["previous"] else None
        rows.append({
            "id": p["id"], "name": p["name"], "destination": p["destination"],
            "base_price": p["price"], "current_pct": current, "current_price": round_price(p["price"] * (1 + current / 100)),
            **d, "growth": growth, "suggestion": suggestion,
        })
    rows.sort(key=lambda r: (r["suggestion"] is None, -r["enquiries"]))
    for h in history:
        pkg = get_package(h["package_id"])
        h["name"] = pkg["name"] if pkg else h["package_id"]
    return {
        "rules": {"window_days": WINDOW_DAYS, "max_up_pct": MAX_UP_PCT, "step_pct": STEP_PCT,
                  "min_enquiries": MIN_ENQUIRIES, "hold_hours": HOLD_HOURS},
        "packages": rows,
        "pending": sum(1 for r in rows if r["suggestion"]),
        "active_holds": holds,
        "history": history,
    }


def decide(package_id: str, action: str, pct: float, reason: str | None) -> dict:
    """Approve a new adjustment (0 = back to base) or dismiss a suggestion. Logged either way."""
    pkg = get_package(package_id)
    if not pkg:
        raise KeyError(package_id)
    if not 0 <= pct <= MAX_UP_PCT:
        raise ValueError(f"Adjustment must be between 0 and {MAX_UP_PCT}%")
    old = adjustments().get(package_id, 0.0)
    now = db.now()
    with db.connect() as c:
        if action == "approved":
            c.execute("INSERT INTO price_rules(package_id, adjustment_pct, reason, updated_at) VALUES (?,?,?,?) "
                      "ON CONFLICT(package_id) DO UPDATE SET adjustment_pct=excluded.adjustment_pct, reason=excluded.reason, updated_at=excluded.updated_at",
                      (package_id, pct, reason, now))
        c.execute("INSERT INTO price_history(package_id, action, old_pct, new_pct, base_price, new_price, reason, created_at) VALUES (?,?,?,?,?,?,?,?)",
                  (package_id, action, old, pct, pkg["price"], round_price(pkg["price"] * (1 + pct / 100)), reason, now))
    return {"package_id": package_id, "action": action, "adjustment_pct": pct if action == "approved" else old}
