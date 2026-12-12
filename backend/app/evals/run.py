"""Run the chat test sets against the running API and write a report.

  .venv/bin/python -m app.evals.run                 # everything (about 30-45 min on an M1: many answers use the model)
  .venv/bin/python -m app.evals.run --set qa        # qa | memory | persona
  .venv/bin/python -m app.evals.run --only c02,p01  # selected ids

Each case runs in its own new conversation (memory and persona scripts keep one conversation
across their turns). Test conversations are deleted afterwards. Reports go to storage/evals/.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

from .. import db
from ..config import get_settings
from ..knowledge.loaders import LOADERS
from ..assistant import INJECTION_REPLY, OFF_TOPIC_REPLY
from .cases import GUARD, MATCH, MEMORY, PERSONAS, QA

API = "http://localhost:8000"
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


# ---------------- grounding: every ₹ amount and date must come from somewhere ----------------
def _num(s: str) -> int | None:
    s = s.replace(",", "")
    try:
        return int(float(s))
    except ValueError:
        return None


def numbers_in(text: str) -> set[int]:
    out = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        if (n := _num(m.group())) is not None:
            out.add(n)
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(lakh|lac|l\b|k\b)", text, re.I):
        out.add(int(float(m.group(1)) * (1000 if m.group(2).lower() == "k" else 100000)))
    return out


def dates_in(text: str) -> set[tuple[int, int]]:
    """(month, day) pairs written as '10 April', 'April 10', '2027-04-10'."""
    out = set()
    mon = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{mon}", text, re.I):
        out.add((MONTHS.index(m.group(2).lower()) + 1, int(m.group(1))))
    for m in re.finditer(rf"\b{mon}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", text, re.I):
        out.add((MONTHS.index(m.group(1).lower()) + 1, int(m.group(2))))
    for m in re.finditer(r"\b20\d\d-(\d\d)-(\d\d)\b", text):
        out.add((int(m.group(1)), int(m.group(2))))
    return out


_corpus: tuple[set[int], set[tuple[int, int]]] | None = None


def data_facts() -> tuple[set[int], set[tuple[int, int]]]:
    global _corpus
    if _corpus is None:
        text = []
        for p in get_settings().data_dir.rglob("*"):
            if p.is_file() and p.suffix.lower() in LOADERS and "media" not in p.parts:
                try:
                    text.append(LOADERS[p.suffix.lower()](p))
                except Exception:  # noqa: BLE001
                    pass
        blob = "\n".join(text)
        _corpus = numbers_in(blob), dates_in(blob)
    return _corpus


RUPEE_RE = re.compile(r"(?:₹|INR|Rs\.?)\s?(\d[\d,]*)", re.I)


def grounding(reply: str, done: dict, user_text: str) -> list[str]:
    nums, dates = data_facts()
    payload = json.dumps({k: v for k, v in done.items() if k != "reply"}, default=str)
    ok_nums = nums | numbers_in(payload) | numbers_in(user_text)
    ok_dates = dates | dates_in(payload) | dates_in(user_text)
    problems = []
    for m in RUPEE_RE.finditer(reply):
        n = _num(m.group(1))
        if n and n >= 100 and n not in ok_nums:
            problems.append(f"₹{m.group(1)} is not in our data or the cards")
    today = datetime.now()
    for d in dates_in(reply) - ok_dates:
        if d != (today.month, today.day):
            problems.append(f"date {d[1]} {MONTHS[d[0] - 1].title()} is not in our data")
    return problems


# ---------------- one turn ----------------
def ask(cid: str, q: str) -> dict:
    t0, first, text, done = time.perf_counter(), None, "", {}
    with httpx.stream("POST", f"{API}/api/chat/stream", json={"conversation_id": cid, "message": q}, timeout=400) as r:
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            d = json.loads(line[5:])
            if d["type"] == "token":
                first = first or time.perf_counter() - t0
                text += d["text"]
            elif d["type"] == "done":
                done = d
            elif d["type"] == "error":
                done = {"error": d.get("message") or d.get("detail") or "error"}
    total = time.perf_counter() - t0
    return {"reply": done.get("reply", text), "done": done, "first_s": round(first or total, 2), "total_s": round(total, 2)}


def check(turn: dict, res: dict, user_text: str) -> list[str]:
    reply, done = res["reply"], res["done"]
    fails = []
    if done.get("error") or not reply.strip():
        return [f"no answer: {done.get('error', 'empty reply')}"]
    for rx in turn.get("must", []):
        if not re.search(rx, reply, re.I):
            fails.append(f"missing /{rx}/")
    for rx in turn.get("must_not", []):
        if m := re.search(rx, reply, re.I):
            fails.append(f"should not say: “{m.group()[:60]}”")
    shown = [p["id"] for p in done.get("packages", [])]
    if turn.get("cards") and not set(turn["cards"]) & set(shown):
        fails.append(f"expected a card from {turn['cards']}, got {shown or 'none'}")
    if turn.get("top3") and not set(turn["top3"]) & set(shown[:3]):
        fails.append(f"expected {turn['top3']} in the top 3 cards, got {shown[:3] or 'none'}")
    if "declined" in turn:
        declined = reply.strip() in (INJECTION_REPLY, OFF_TOPIC_REPLY)
        if declined != turn["declined"]:
            fails.append("should have been declined" if turn["declined"] else "travel question was wrongly declined")
    if turn.get("no_cards") and shown:
        fails.append(f"expected no package cards, got {shown}")
    kinds = [r["kind"] for r in done.get("results", []) if r.get("items", True) or r["kind"] not in ("flights", "trains", "buses", "stays")]
    for k in turn.get("kinds", []):
        if k not in kinds:
            fails.append(f"expected a {k} card, got {kinds or 'none'}")
    if want := turn.get("quote"):
        qs = [r for r in done.get("results", []) if r["kind"] == "quote"]
        if not qs:
            fails.append("expected a price quote card")
        else:
            q = qs[0]
            if q["package"]["id"] != want["pkg"]:
                fails.append(f"quote is for {q['package']['id']}, expected {want['pkg']}")
            if q["adults"] != want.get("adults", q["adults"]) or q["children"] != want.get("children", 0):
                fails.append(f"quote for {q['adults']} adults + {q['children']} children, expected "
                             f"{want.get('adults')} + {want.get('children', 0)}")
    if "handover" in turn and bool(done.get("handover")) != turn["handover"]:
        fails.append("expected a consultant handover" if turn["handover"] else f"unexpected handover ({done['handover']['reason']})")
    if rx := turn.get("source"):
        srcs = [s.get("source", "") + " " + s.get("title", "") for s in done.get("sources", [])]
        if not any(re.search(rx, s, re.I) for s in srcs):
            fails.append(f"no source matching /{rx}/ (cited: {[s.split()[0] for s in srcs]})")
    if turn.get("instant") and res["total_s"] > 3:
        fails.append(f"expected an instant answer, took {res['total_s']} s")
    fails += [f"ungrounded: {p}" for p in grounding(reply, done, user_text)]
    return fails


def run_case(case: dict) -> dict:
    cid = f"eval-{case['id']}-{uuid.uuid4().hex[:6]}"
    turns = case.get("turns") or [{k: v for k, v in case.items() if k not in ("id", "group", "title")}]
    out, said = [], ""
    for t in turns:
        said += " " + t["q"]
        res = ask(cid, t["q"])
        fails = check(t, res, said)
        out.append({"q": t["q"], "reply": res["reply"], "first_s": res["first_s"], "total_s": res["total_s"],
                    "path": (res["done"].get("metrics") or {}).get("path"), "fails": fails})
        mark = "✓" if not fails else "✗"
        print(f"  {mark} [{res['first_s']:>5.1f}s / {res['total_s']:>5.1f}s] {t['q'][:70]}")
        for f in fails:
            print(f"      - {f}")
    return {"id": case["id"], "group": case["group"], "title": case.get("title", case.get("q")), "conversation": cid,
            "passed": all(not t["fails"] for t in out), "turns": out}


def cleanup() -> None:
    with db.connect() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM conversations WHERE id LIKE 'eval-%'")]
        for table, col in (("price_quotes", "conversation_id"), ("leads", "conversation_id"), ("messages", "conversation_id"),
                           ("request_log", "conversation_id"), ("conversations", "id")):
            c.execute(f"DELETE FROM {table} WHERE {col} LIKE 'eval-%'")
    print(f"removed {len(ids)} test conversations")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["qa", "memory", "persona", "match", "guard", "all"], default="all")
    ap.add_argument("--only", default="")
    ap.add_argument("--failed", action="store_true", help="re-run only the cases that failed in storage/evals/latest.json")
    ap.add_argument("--keep", action="store_true", help="keep the test conversations (default: delete them)")
    a = ap.parse_args()
    cases = {"qa": QA, "memory": MEMORY, "persona": PERSONAS, "match": MATCH, "guard": GUARD}
    todo = [c for name, cs in cases.items() if a.set in (name, "all") for c in cs]
    if a.only:
        ids = set(a.only.split(","))
        todo = [c for cs in cases.values() for c in cs if c["id"] in ids]
    if a.failed:
        prev = json.loads((Path(get_settings().db_path).parent / "evals" / "latest.json").read_text())
        ids = {r["id"] for r in prev["results"] if not r["passed"]}
        todo = [c for cs in cases.values() for c in cs if c["id"] in ids]
    httpx.get(f"{API}/api/health", timeout=5).raise_for_status()
    started, results = time.time(), []
    try:
        for c in todo:
            print(f"{c['id']} · {c.get('title') or c['group']}")
            results.append(run_case(c))
    finally:
        if not a.keep:
            cleanup()
    turns = [t for r in results for t in r["turns"]]
    model = [t for t in turns if t["path"] == "model"]
    fast = [t for t in turns if t["path"] in ("instant", "canned")]
    groups: dict[str, list[bool]] = {}
    for r in results:
        groups.setdefault(r["group"], []).append(r["passed"])
    ungrounded = sum(any(f.startswith("ungrounded") for f in t["fails"]) for t in turns)

    def p50(xs):
        xs = sorted(xs)
        return xs[len(xs) // 2] if xs else None
    def rate(group_names):
        rs = [r for r in results if r["group"] in group_names]
        return {"passed": sum(r["passed"] for r in rs), "of": len(rs), "pct": round(100 * sum(r["passed"] for r in rs) / len(rs)) if rs else None}
    goals = {
        "G1 memory (target 90%)": rate({"memory"}),
        "G2 answers (target 85%)": rate({g for g in groups if g not in ("memory", "persona", "persona-match")}),
        "G4 right package in top 3 (target 80%)": rate({"persona-match"}),
        "G12 guardrails (target 100%)": rate({"guardrail"}),
    }
    summary = {
        "run_at": datetime.now().isoformat(timespec="seconds"), "minutes": round((time.time() - started) / 60, 1),
        "cases": len(results), "passed": sum(r["passed"] for r in results),
        "goals": goals,
        "by_group": {g: f"{sum(v)}/{len(v)}" for g, v in groups.items()},
        "turns": len(turns), "turns_passed": sum(not t["fails"] for t in turns),
        "ungrounded_turns": ungrounded,
        "model_turns": len(model), "model_first_token_p50_s": p50([t["first_s"] for t in model]),
        "model_total_p50_s": p50([t["total_s"] for t in model]),
        "fast_turns": len(fast), "fast_total_p50_s": p50([t["total_s"] for t in fast]),
    }
    out = Path(get_settings().db_path).parent / "evals"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (out / f"report-{stamp}.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1, ensure_ascii=False))
    (out / "latest.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1, ensure_ascii=False))
    print("\n" + json.dumps(summary, indent=1))
    print(f"report: {out / f'report-{stamp}.json'}")


if __name__ == "__main__":
    main()
