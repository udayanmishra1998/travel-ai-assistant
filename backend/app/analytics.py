"""Dashboard analytics computed from the conversations/messages/leads tables."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from . import db
from .knowledge.catalogue import packages_for_destination
from .knowledge import quotes, recommend
from .knowledge.catalogue import load_packages
from .tagging import INTENT_LABELS

COST_PER_CONTACT_INR = 150      # default cost of one call/email handled by an agent; editable on /admin (settings table)


def cost_per_contact() -> int:
    try:
        return int(float(db.get_setting("cost_per_contact_inr", str(COST_PER_CONTACT_INR))))
    except ValueError:
        return COST_PER_CONTACT_INR


class _Scoped:
    """Runs the dashboard's queries on real chats only, sample (seeded) chats only, or both.

    Sample conversations have ids starting 'seed-'. Temp views filter the three tables and
    every query's FROM/JOIN is pointed at them, so each metric respects the filter.
    """
    def __init__(self, c, data: str):
        self.c = c
        cond = {"real": "NOT LIKE 'seed-%'", "sample": "LIKE 'seed-%'"}.get(data)
        self.on = cond is not None
        if self.on:
            c.execute(f"CREATE TEMP VIEW v_conversations AS SELECT * FROM conversations WHERE id {cond}")
            c.execute(f"CREATE TEMP VIEW v_messages AS SELECT * FROM messages WHERE conversation_id {cond}")
            c.execute(f"CREATE TEMP VIEW v_leads AS SELECT * FROM leads WHERE COALESCE(conversation_id, '') {cond}")

    def execute(self, sql: str, params=()):
        if self.on:
            sql = re.sub(r"\b(FROM|JOIN)\s+(conversations|messages|leads)\b", r"\1 v_\2", sql)
        return self.c.execute(sql, params)
IST = timedelta(hours=5, minutes=30)
HANDOVER_LABELS = {
    "booking_intent": "Booking intent", "customer_request": "Asked for consultant", "complaint": "Complaint",
    "destination_not_offered": "Destination not offered", "unanswered": "Bot couldn't answer", None: "Other", "": "Other",
}


def _pct(a: float, b: float) -> float | None:
    return round(100 * a / b, 1) if b else None


def _delta(cur: float, prev: float) -> float | None:
    return round(100 * (cur - prev) / prev, 1) if prev else None


def _period(c, since: str, until: str, cost: int = COST_PER_CONTACT_INR) -> dict:
    convs = c.execute("SELECT id, started_at FROM conversations WHERE started_at >= ? AND started_at < ?", (since, until)).fetchall()
    ids = {r["id"] for r in convs}
    leads = c.execute("SELECT COUNT(*) FROM leads WHERE created_at >= ? AND created_at < ?", (since, until)).fetchone()[0]
    a = c.execute(
        "SELECT COUNT(*) n, SUM(answered=0) unanswered, SUM(feedback=1) up, SUM(feedback=-1) down FROM messages "
        "WHERE role='assistant' AND created_at >= ? AND created_at < ?", (since, until)).fetchone()
    lead_convs = {r[0] for r in c.execute("SELECT DISTINCT conversation_id FROM leads WHERE created_at >= ? AND created_at < ?", (since, until))}
    resolved = len(ids - lead_convs)
    after_hours = 0
    for r in convs:
        h = (datetime.fromisoformat(r["started_at"]) + IST).hour
        after_hours += h < 9 or h >= 19
    return {
        "conversations": len(ids),
        "leads": leads,
        "lead_rate": _pct(leads, len(ids)),
        "resolved_by_bot": resolved,
        "deflection_rate": _pct(resolved, len(ids)),
        "savings_inr": resolved * cost,
        "answer_rate": _pct((a["n"] or 0) - (a["unanswered"] or 0), a["n"] or 0),
        "satisfaction": _pct(a["up"] or 0, (a["up"] or 0) + (a["down"] or 0)),
        "after_hours_share": _pct(after_hours, len(ids)),
    }


TYPE_LABELS = {"flight": "Flight", "train": "Train", "bus": "Bus", "hotel": "Hotel"}


def _travel(c, s: str, p: str, e: str) -> dict:
    """Demand for flights, trains, hotels and routes, from tagged customer messages."""
    rows = c.execute(
        "SELECT lookup_type, origin, destination_place, hotel_stars, lookup_found, created_at FROM messages "
        "WHERE role='user' AND lookup_type IS NOT NULL AND created_at >= ? AND created_at < ?", (p, e)).fetchall()

    mix, mix_prev = Counter(), Counter()
    routes = defaultdict(lambda: {"cur": 0, "prev": 0, "found": 0})
    hotels = defaultdict(lambda: {"cur": 0, "prev": 0, "found": 0, "stars": Counter()})
    origins, unmet = Counter(), Counter()
    for r in rows:
        cur = r["created_at"] >= s
        for t in (r["lookup_type"] or "").split(","):
            if not t:
                continue
            (mix if cur else mix_prev)[t] += 1
            if t in ("flight", "train", "bus") and r["destination_place"]:
                key = (t, r["origin"] or "Any city", r["destination_place"])
                routes[key]["cur" if cur else "prev"] += 1
                if cur:
                    routes[key]["found"] += r["lookup_found"] or 0
                    if r["origin"]:
                        origins[(r["origin"], t)] += 1
            if t == "hotel" and r["destination_place"]:
                h = hotels[r["destination_place"]]
                h["cur" if cur else "prev"] += 1
                if cur:
                    h["found"] += r["lookup_found"] or 0
                    if r["hotel_stars"]:
                        h["stars"][r["hotel_stars"]] += 1
            if cur and r["lookup_found"] == 0:
                unmet[(t, r["origin"] or "", r["destination_place"] or "")] += 1

    route_rows = [
        {"type": TYPE_LABELS[t], "origin": o, "destination": d, "searches": v["cur"], "previous": v["prev"],
         "growth": _delta(v["cur"], v["prev"]), "found_rate": _pct(v["found"], v["cur"])}
        for (t, o, d), v in routes.items() if v["cur"]
    ]
    route_rows.sort(key=lambda x: -x["searches"])
    trending_routes = sorted([x for x in route_rows if x["previous"] >= 2 and x["searches"] >= 4 and (x["growth"] or 0) > 0],
                             key=lambda x: -x["growth"])[:5]

    hotel_rows = [
        {"city": city, "searches": v["cur"], "previous": v["prev"], "growth": _delta(v["cur"], v["prev"]),
         "found_rate": _pct(v["found"], v["cur"]), "stars": {str(k): n for k, n in sorted(v["stars"].items())}}
        for city, v in hotels.items() if v["cur"]
    ]
    hotel_rows.sort(key=lambda x: -x["searches"])

    dep = defaultdict(lambda: {"flight": 0, "train": 0, "bus": 0})
    for (o, t), n in origins.items():
        dep[o][t] += n
    departure = sorted(({"city": o, **v, "total": v["flight"] + v["train"] + v["bus"]} for o, v in dep.items()), key=lambda x: -x["total"])

    unmet_rows = [
        {"type": TYPE_LABELS.get(t, t), "origin": o, "destination": d, "searches": n,
         "label": (f"{o} → {d}" if o and t != "hotel" else f"Hotels in {d}" if t == "hotel" else f"Any city → {d}")}
        for (t, o, d), n in unmet.most_common(8) if d
    ]

    # Unmet demand rolled up by destination (a destination asked about from many cities still stands out)
    by_dest = defaultdict(lambda: Counter())
    for (t, _o, d), n in unmet.items():
        if d:
            by_dest[d][TYPE_LABELS.get(t, t)] += n
    unmet_destinations = sorted(
        ({"destination": d, "searches": sum(cnt.values()), "by_type": dict(cnt)} for d, cnt in by_dest.items()),
        key=lambda x: -x["searches"])[:8]

    web = c.execute(
        "SELECT COUNT(*) n, SUM(web_used=1) w FROM messages WHERE role='assistant' AND created_at >= ? AND created_at < ?", (s, e)).fetchone()

    return {
        "mix": [{"type": TYPE_LABELS[t], "searches": mix[t], "previous": mix_prev[t], "growth": _delta(mix[t], mix_prev[t])}
                for t in ("flight", "train", "bus", "hotel")],
        "routes": route_rows[:12],
        "trending_routes": trending_routes,
        "hotels": hotel_rows[:10],
        "departure_cities": departure[:8],
        "unmet": unmet_rows,
        "unmet_destinations": unmet_destinations,
        "web_searches": web["w"] or 0,
        "web_share": _pct(web["w"] or 0, web["n"] or 0),
    }


def dashboard(days: int = 30, data: str = "all") -> dict:
    end = datetime.now(timezone.utc) + timedelta(minutes=1)
    since = end - timedelta(days=days)
    prev = since - timedelta(days=days)
    s, e, p = since.isoformat(), end.isoformat(), prev.isoformat()

    cost = cost_per_contact()
    with db.connect() as raw:
        c = _Scoped(raw, data)
        sample = raw.execute("SELECT COUNT(*) FROM conversations WHERE id LIKE 'seed-%' AND started_at >= ?", (s,)).fetchone()[0]
        real = raw.execute("SELECT COUNT(*) FROM conversations WHERE id NOT LIKE 'seed-%' AND started_at >= ?", (s,)).fetchone()[0]
        cur, before = _period(c, s, e, cost), _period(c, p, s, cost)
        kpis = {}
        for k, v in cur.items():
            pv = before[k]
            if v is None or not pv:
                d, unit = None, None
            elif k.endswith(("_rate", "_share")) or k == "satisfaction":
                d, unit = round(v - pv, 1), "pp"      # rates: percentage-point change
            else:
                d, unit = _delta(v, pv), "%"
            kpis[k] = {"value": v, "delta": d, "delta_unit": unit}

        # ---- daily series
        series = defaultdict(lambda: {"conversations": 0, "leads": 0})
        for r in c.execute("SELECT substr(started_at,1,10) d, COUNT(*) n FROM conversations WHERE started_at >= ? GROUP BY d", (s,)):
            series[r["d"]]["conversations"] = r["n"]
        for r in c.execute("SELECT substr(created_at,1,10) d, COUNT(*) n FROM leads WHERE created_at >= ? GROUP BY d", (s,)):
            series[r["d"]]["leads"] = r["n"]
        daily = []
        for i in range(days + 1):
            d = (since + timedelta(days=i)).date().isoformat()
            daily.append({"date": d, **series.get(d, {"conversations": 0, "leads": 0})})

        # ---- user turns in period
        users = c.execute(
            "SELECT conversation_id, intent, destinations, not_offered, created_at FROM messages WHERE role='user' AND created_at >= ? AND created_at < ?",
            (p, e),
        ).fetchall()

        intents = Counter(r["intent"] or "general" for r in users if r["created_at"] >= s)
        intent_rows = [{"intent": k, "label": INTENT_LABELS.get(k, k), "count": n} for k, n in intents.most_common()]

        # destination demand = distinct conversations mentioning it
        demand_cur, demand_prev = defaultdict(set), defaultdict(set)
        offered_flag = {}
        for r in users:
            bucket = demand_cur if r["created_at"] >= s else demand_prev
            for d in json.loads(r["destinations"] or "[]"):
                bucket[d].add(r["conversation_id"]); offered_flag.setdefault(d, True)
            for d in json.loads(r["not_offered"] or "[]"):
                bucket[d].add(r["conversation_id"]); offered_flag[d] = False

        lead_by_dest = Counter(r["destination"] for r in c.execute("SELECT destination FROM leads WHERE created_at >= ?", (s,)) if r["destination"])
        destinations = []
        for d, convs in demand_cur.items():
            n_pk = len(packages_for_destination(d)) if offered_flag.get(d, True) else 0
            prev_n = len(demand_prev.get(d, ()))
            destinations.append({
                "destination": d, "conversations": len(convs), "previous": prev_n,
                "growth": _delta(len(convs), prev_n), "packages": n_pk, "offered": n_pk > 0, "leads": lead_by_dest.get(d, 0),
            })
        destinations.sort(key=lambda x: -x["conversations"])

        median = sorted(x["conversations"] for x in destinations)[len(destinations) // 2] if destinations else 0
        opportunities = []
        for x in destinations:
            if x["packages"] == 0 and x["conversations"] >= max(3, median * 0.5):
                opportunities.append({**x, "type": "New package", "note": f"{x['conversations']} chats, no package. {x['leads']} leads."})
            elif x["packages"] == 1 and x["conversations"] >= median * 1.5:
                opportunities.append({**x, "type": "Expand range", "note": f"High demand, only 1 package."})
        opportunities.sort(key=lambda x: (x["type"] != "New package", -x["conversations"]))

        trending = sorted(
            [x for x in destinations if x["previous"] >= 4 and x["conversations"] >= 6 and x["growth"] is not None],
            key=lambda x: -x["growth"],
        )[:6]

        # ---- information gaps: question before an unanswered / thumbs-down reply
        gaps_raw = c.execute(
            """
            SELECT a.answered, a.feedback,
                   (SELECT u.content FROM messages u WHERE u.conversation_id=a.conversation_id AND u.role='user' AND u.id < a.id
                    ORDER BY u.id DESC LIMIT 1) AS question
            FROM messages a
            WHERE a.role='assistant' AND a.created_at >= ? AND (a.answered=0 OR a.feedback=-1)
            """, (s,)).fetchall()
        gq = Counter()
        gkind = {}
        for r in gaps_raw:
            if r["question"]:
                gq[r["question"]] += 1
                gkind[r["question"]] = "Unanswered" if r["answered"] == 0 else "Thumbs down"
        gaps = [{"question": q, "count": n, "kind": gkind[q]} for q, n in gq.most_common(10)]

        # ---- funnel: each stage = conversations that reached it (shown as a share of all conversations)
        conv_ids = {r[0] for r in c.execute("SELECT id FROM conversations WHERE started_at >= ? AND started_at < ?", (s, e))}
        stage_sets = {"engaged": set(), "shown": set(), "price": set(), "handed": set(), "booked": set()}
        for r in c.execute("SELECT conversation_id FROM messages WHERE role='user' AND created_at >= ? GROUP BY conversation_id "
                           "HAVING COUNT(*) >= 2", (s,)):
            stage_sets["engaged"].add(r[0])
        for r in c.execute("SELECT conversation_id, packages, results FROM messages WHERE role='assistant' AND created_at >= ?", (s,)):
            kinds = {x.get("kind") for x in json.loads(r["results"] or "[]")}
            if (r["packages"] or "[]") != "[]" or kinds & {"compare", "itinerary", "quote"}:
                stage_sets["shown"].add(r[0])
            if "quote" in kinds:
                stage_sets["price"].add(r[0])
        for r in c.execute("SELECT conversation_id, content FROM messages WHERE role='user' AND created_at >= ?", (s,)):
            if quotes.COST_RE.search(r["content"]) or quotes.OFFER_RE.search(r["content"]):
                stage_sets["price"].add(r[0])
        for r in c.execute("SELECT conversation_id, status FROM leads WHERE created_at >= ?", (s,)):
            stage_sets["handed"].add(r[0])
            if r["status"] == "converted":
                stage_sets["booked"].add(r[0])
        total = len(conv_ids)
        funnel = [{"stage": "Conversations", "count": total, "pct": 100.0}]
        for key, label in (("engaged", "Engaged (2+ questions)"), ("shown", "Shown packages"), ("price", "Asked price or offers"),
                           ("handed", "Handed to a consultant"), ("booked", "Booked")):
            n = len(stage_sets[key] & conv_ids)
            funnel.append({"stage": label, "count": n, "pct": _pct(n, total)})

        channels = [{"channel": r["channel"], "count": r["n"]} for r in
                    c.execute("SELECT channel, COUNT(*) n FROM conversations WHERE started_at >= ? GROUP BY channel ORDER BY n DESC", (s,))]
        lead_reasons = [{"reason": HANDOVER_LABELS.get(r["reason"], r["reason"]), "count": r["n"]} for r in
                        c.execute("SELECT reason, COUNT(*) n FROM leads WHERE created_at >= ? GROUP BY reason ORDER BY n DESC", (s,))]

        leads = [dict(r) | {"reason_label": HANDOVER_LABELS.get(r["reason"], r["reason"])} for r in
                 c.execute("SELECT * FROM leads WHERE created_at >= ? ORDER BY created_at DESC LIMIT 100", (s,))]

        travel = _travel(c, s, p, e)
        people = _segments(c, s, p, e, days)

    return {
        "travel": travel,
        "days": days,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cost_per_contact_inr": cost,
        "data": data,
        "data_mix": {"sample": sample, "real": real},
        "segments": people["segments"],
        "interests": people["interests"],
        "audiences": people["audiences"],
        "kpis": kpis,
        "daily": daily,
        "intents": intent_rows,
        "destinations": destinations[:15],
        "trending": trending,
        "opportunities": opportunities[:6],
        "gaps": gaps,
        "funnel": funnel,
        "channels": channels,
        "lead_reasons": lead_reasons,
        "leads": leads,
        "insights": _insights(cur, destinations, opportunities, trending, gaps, intent_rows, travel),
    }


def _insights(cur, destinations, opportunities, trending, gaps, intents, travel) -> list[str]:
    out = []
    o = next((x for x in opportunities if x["type"] == "New package"), None)
    if o:
        out.append(f"**{o['destination']}** was asked about in {o['conversations']} chats but has no package. Strong candidate for a new product.")
    if trending:
        t = trending[0]
        out.append(f"Interest in **{t['destination']}** is up {t['growth']:.0f}% versus the previous period.")
    if travel["unmet_destinations"]:
        u = travel["unmet_destinations"][0]
        kinds = ", ".join(f"{n} {k.lower()}" for k, n in u["by_type"].items())
        out.append(f"**{u['destination']}** had {u['searches']} flight/train/hotel searches we couldn't serve ({kinds}). Consider adding supply or a partner.")
    if travel["trending_routes"]:
        r = travel["trending_routes"][0]
        out.append(f"Fastest-rising route: **{r['origin']} → {r['destination']}** ({r['type'].lower()}s) up {r['growth']:.0f}%.")
    if gaps:
        out.append(f"Top unanswered question: “{gaps[0]['question']}” ({gaps[0]['count']}×). Add it to the FAQ.")
    if cur["deflection_rate"] is not None:
        out.append(f"The assistant resolved {cur['deflection_rate']:.0f}% of chats without a consultant, saving about ₹{cur['savings_inr']:,}.")
    po = next((i for i in intents if i["intent"] == "price_offers"), None)
    if po:
        out.append(f"{po['count']} questions were about price and offers. Promotions are a strong lever for campaigns.")
    return out


# ---------------- performance (G14) ----------------
FIRST_TOKEN_TARGET_MS = 3000
TOTAL_TARGET_MS = 15000


def _percentile(values: list[int], q: float) -> int | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def performance(days: int = 7) -> dict:
    """Latency and token use per answer path, from request_log (real requests only; seeded chats have no timings)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM request_log WHERE created_at >= ?", (since,))]
    out = []
    for path, label in (("model", "Model-written answers"), ("instant", "Instant answers (code)"), ("canned", "Fixed replies")):
        rs = [r for r in rows if r["path"] == path]
        if not rs:
            continue
        ft = [r["first_token_ms"] for r in rs if r["first_token_ms"] is not None]
        tot = [r["total_ms"] for r in rs if r["total_ms"] is not None]
        pt = [r["prompt_tokens"] for r in rs if r["prompt_tokens"]]
        out.append({
            "path": path, "label": label, "requests": len(rs),
            "first_token_p50": _percentile(ft, .5), "first_token_p90": _percentile(ft, .9),
            "total_p50": _percentile(tot, .5), "total_p90": _percentile(tot, .9),
            "first_token_ok": round(100 * sum(x <= FIRST_TOKEN_TARGET_MS for x in ft) / len(ft)) if ft else None,
            "total_ok": round(100 * sum(x <= TOTAL_TARGET_MS for x in tot) / len(tot)) if tot else None,
            "prompt_tokens_avg": round(sum(pt) / len(pt)) if pt else None,
            "output_tokens_avg": round(sum(r["output_tokens"] or 0 for r in rs) / len(rs)) if pt else None,
            "prompt_eval_share": round(100 * sum(r["prompt_eval_ms"] or 0 for r in rs) / max(sum(tot), 1)) if pt else None,
        })
    return {"days": days, "requests": len(rows), "targets": {"first_token_ms": FIRST_TOKEN_TARGET_MS, "total_ms": TOTAL_TARGET_MS},
            "paths": out}


# ---------------- segments, interest trends, marketing audiences (A2, A4, A8) ----------------
SEGMENT_LABELS = {"honeymoon": "Couples & honeymooners", "family": "Families", "group": "Friends & groups",
                  "solo": "Solo travellers", "unknown": "Not stated yet"}
SEGMENT_PARTY = {"honeymoon": (2, 0), "family": (2, 2), "group": (6, 0), "solo": (1, 0)}  # for offers that need a group size
INTEREST_INTENTS = {"recommendation", "destination_info", "comparison", "general"}
SEGMENT_PHRASE = {"honeymoon": "couples", "family": "families", "group": "friends travelling together", "solo": "solo travellers"}
SEGMENT_WORD = {"honeymoon": "honeymoon", "family": "family", "group": "group of friends", "solo": "solo"}


def _inr(n: int) -> str:
    """Indian grouping: 318000 -> ₹3,18,000."""
    s = str(int(n))
    head, tail = s[:-3], s[-3:]
    head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1]) if head else ""
    return "₹" + (head + "," if head else "") + tail


def _segments(c, s: str, p: str, e: str, days: int) -> dict:
    """Who is asking (segment), what they enjoy (interest themes) and the audiences worth a campaign."""
    rows = c.execute("SELECT conversation_id, content, trip_type, destinations, not_offered, budget, intent, created_at "
                     "FROM messages WHERE role='user' AND created_at >= ? AND created_at < ? ORDER BY id", (p, e)).fetchall()
    leads = {r["conversation_id"]: r["status"] for r in c.execute("SELECT conversation_id, status FROM leads WHERE created_at >= ?", (p,))}
    conv: dict[str, dict] = {}
    for r in rows:
        v = conv.setdefault(r["conversation_id"], {"cur": False, "start": r["created_at"], "trip": None, "solo": False,
                                                   "dests": Counter(), "themes": set(), "budget": None, "price": False})
        v["cur"] = v["cur"] or r["created_at"] >= s
        v["trip"] = r["trip_type"] or v["trip"]
        v["solo"] = v["solo"] or bool(quotes.SOLO_RE.search(r["content"]))
        for d in json.loads(r["destinations"] or "[]") + json.loads(r["not_offered"] or "[]"):
            v["dests"][d] += 1
        if (r["intent"] or "general") in INTEREST_INTENTS:  # "is food included?" is a policy question, not an interest
            v["themes"] |= set(recommend.themes_in(r["content"]))
        v["budget"] = r["budget"] or v["budget"]
        v["price"] = v["price"] or r["intent"] == "price_offers"
    for v in conv.values():
        v["seg"] = v["trip"] or ("solo" if v["solo"] else "unknown")
    cur = {k: v for k, v in conv.items() if v["cur"]}
    prev = {k: v for k, v in conv.items() if not v["cur"]}
    total = len(cur) or 1

    # A4 segments
    segments = []
    for seg, label in SEGMENT_LABELS.items():
        members = [(k, v) for k, v in cur.items() if v["seg"] == seg]
        if not members:
            continue
        dests, themes = Counter(), Counter()
        budgets = sorted(v["budget"] for _, v in members if v["budget"])
        for _, v in members:
            dests.update(set(v["dests"]))
            themes.update(v["themes"])
        n_prev = sum(1 for v in prev.values() if v["seg"] == seg)
        segments.append({
            "segment": seg, "label": label, "conversations": len(members), "share": _pct(len(members), total),
            "growth": _delta(len(members), n_prev),
            "top_destinations": [d for d, _ in dests.most_common(3)], "top_interests": [t for t, _ in themes.most_common(2)],
            "median_budget": budgets[len(budgets) // 2] if budgets else None,
            "lead_rate": _pct(sum(1 for k, _ in members if k in leads), len(members)),
            "price_rate": _pct(sum(1 for _, v in members if v["price"]), len(members)),
        })
    segments.sort(key=lambda x: (x["segment"] == "unknown", -x["conversations"]))

    # A2 interest trends: conversations mentioning each theme, this period vs the previous one, by week
    weeks = max(1, (days + 6) // 7)
    start = datetime.fromisoformat(s)
    interests = []
    for theme in recommend.THEMES:
        now_ids = [k for k, v in cur.items() if theme in v["themes"]]
        if not now_ids:
            continue
        before = sum(1 for v in prev.values() if theme in v["themes"])
        weekly = [0] * weeks
        dests = Counter()
        for k in now_ids:
            w = min(weeks - 1, max(0, (datetime.fromisoformat(cur[k]["start"]) - start).days // 7))
            weekly[w] += 1
            dests.update(set(cur[k]["dests"]))
        interests.append({"theme": theme, "conversations": len(now_ids), "previous": before, "growth": _delta(len(now_ids), before),
                          "share": _pct(len(now_ids), total), "weekly": weekly, "top_destination": (dests.most_common(1) or [("", 0)])[0][0]})
    interests.sort(key=lambda x: -x["conversations"])

    # A8 marketing audiences: segment x interest, with the package and offer to promote
    pkgs = {p["id"]: p for p in load_packages()}
    audiences = []
    for seg in ("honeymoon", "family", "group", "solo"):
        members = {k: v for k, v in cur.items() if v["seg"] == seg}
        themes = Counter(t for v in members.values() for t in v["themes"])
        for theme, n in themes.most_common(3):
            if n < 4:
                continue
            ids = [k for k, v in members.items() if theme in v["themes"]]
            # Promote what this audience actually asked about: their most-asked destination we have a package for,
            # preferring one that suits the segment; otherwise the catalogue's best match for segment + interest.
            asked = Counter(d for k in ids for d in members[k]["dests"])
            fit = recommend.THEMES[theme][1]
            scored = {}
            for d, n in asked.items():
                for x in packages_for_destination(d):
                    if x["id"] in pkgs:
                        o = pkgs[x["id"]]
                        scored[o["id"]] = scored.get(o["id"], 0) + n + 3 * fit.get(o["id"], 0) + (2 if seg in o["trip_type"].lower() else 0)
            best = max(scored.items(), key=lambda kv: kv[1], default=(None, 0))
            pkg = pkgs[best[0]] if best[0] and fit.get(best[0]) else None  # must actually offer the interest
            if pkg is None:
                recs = recommend.recommend([f"{SEGMENT_WORD[seg]} trip, {theme}"])
                if not recs:
                    continue
                pkg = pkgs[recs[0][0]["id"]]
            adults, kids = SEGMENT_PARTY[seg]
            offers = [o for o in quotes.offers_for(pkg, adults, kids)
                      if seg == "honeymoon" or "honeymoon" not in o["title"].lower()]  # don't pitch honeymoon perks to families
            hook = next((o for o in offers if o["applies"]), None) or next((o for o in offers if o["status"] == "upcoming"), None)
            reachable = [k for k in ids if k in leads]
            audiences.append({
                "name": f"{SEGMENT_LABELS[seg]} into {theme}", "segment": seg, "theme": theme, "size": len(ids),
                "reachable": len(reachable), "booked": sum(1 for k in reachable if leads[k] == "converted"),
                "package": {"id": pkg["id"], "name": pkg["name"], "price": pkg["price"]},
                "offer": ({"title": hook["title"], "benefit": hook["benefit"], "status": hook["status"]} if hook else None),
                "message": f"{theme[0].upper() + theme[1:]} for {SEGMENT_PHRASE[seg]}: {pkg['name']}, from {_inr(pkg['price'])} per person"
                           + (f". {hook['title']}: {hook['description'].rstrip('.')}" + (" (from " + hook["window"].split(" to ")[0] + ")"
                              if hook["status"] == "upcoming" else "") if hook else "") + ".",
            })
    audiences.sort(key=lambda x: -x["size"])
    return {"segments": segments, "interests": interests[:10], "audiences": audiences[:8]}
