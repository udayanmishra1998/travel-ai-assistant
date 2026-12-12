"""Retrieval check: for paraphrased customer questions, is the expected document in the top 3?
Run after changing chunking, embeddings or query expansion:  .venv/bin/python -m app.eval_retrieval"""
import asyncio, sys
# run from backend/: .venv/bin/python -m app.eval_retrieval
from .assistant import _retrieve
CASES = [
    ("Can I get my money back if I cancel?", "refund|cancellation"),
    ("What happens if I call off the trip 20 days before?", "cancellation"),
    ("Do I need to pay everything upfront?", "payment"),
    ("Is there any discount for newly married couples?", "offers|promotions"),
    ("Can my kid stay for free?", "offers|promotions"),
    ("Is the visa fee part of the Bali price?", "bali|visa"),
    ("What should I pack for the Swiss Alps?", "switzerland|destinations"),
    ("Which places will we see on the Kerala tour?", "kerala"),
    ("Are meals included on the houseboat?", "kerala"),
    ("Do you cover medical emergencies abroad?", "insurance|faq"),
    ("How many days does the Vietnam trip take?", "vietnam"),
    ("Is Thailand visa free for Indians?", "visa|thailand"),
]
import re
async def main():
    ok = 0
    for q, want in CASES:
        hits = await _retrieve(q, k=3)
        srcs = [c.source for c, _ in hits]
        good = any(re.search(want, s, re.I) for s in srcs)
        ok += good
        print(("✓" if good else "✗"), q[:52].ljust(52), "→", ", ".join(s.split("/")[-1][:34] for s in srcs))
    print(f"{ok}/{len(CASES)} found the expected source in the top 3")
asyncio.run(main())
