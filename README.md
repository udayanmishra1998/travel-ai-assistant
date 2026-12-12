# Travel AI Assistant

AI holiday travel advisor (chat) plus a customer insights dashboard. Runs fully locally with Ollama.

## Stack
- **Frontend:** React + Vite + TypeScript (`frontend/`). Routes: `/` → `/chats` (assistant), `/admin` (insights).
- **Backend:** Python + FastAPI (`backend/`), API under `/api`.
- **LLM:** Ollama on `localhost:11434` (chat model `qwen3.5:4b`, embeddings `nomic-embed-text`). All settings live in `backend/.env`.

## Structure
- `frontend/` — React app (dev server proxies `/api` to the backend on :8000)
- `backend/` — FastAPI app (`app/main.py`, `app/config.py`, `app/llm.py`, `app/routers/`)
- `data/` — sample travel content (see `data/README.md`)
- `docs/` — product notes and feature scope

## Run locally
Prerequisites: Node 20+, Python 3.11+, Ollama running.

```bash
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
```

Backend:
```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Build the search index from `data/` (re-run whenever data changes):
```bash
cd backend
.venv/bin/python -m app.ingest
```

Frontend:
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Health check: http://localhost:8000/api/health

## How the assistant answers
1. **Knowledge index / RAG** (`app/knowledge/loaders.py`, `index.py`, `app/ingest.py`): PDFs, DOCX, XLSX, CSV and TXT under `data/` are split into ~1,200-character chunks (150 overlap) and embedded with `nomic-embed-text` (`ollama pull nomic-embed-text`, then `.venv/bin/python -m app.ingest`), stored in `backend/storage/vectors/`. Search is hybrid: 0.35 × BM25 + 0.65 × cosine, top 3 chunks, using nomic's `search_document:` / `search_query:` prefixes. Everyday phrasing is expanded to policy wording before searching ("call off" → cancellation, "money back" → refund, "newly married" → Honeymoon Special). Without the embedding model it falls back to BM25 only. Check retrieval with `.venv/bin/python -m app.eval_retrieval` (12 paraphrased questions: 9/12 keyword-only, 12/12 hybrid + expansion). Cancellation charges for "cancel N days before" are computed from the policy's slabs in code, because the model misread the table.
2. **Package catalogue** (`catalogue.py`): `packages_master.csv` is the source of truth for prices, dates and inclusions.
3. **Matcher** (`matcher.py`): budget, month, trip type, duration and destination are pulled from the customer's words and the catalogue is filtered in code, because small local models are unreliable at price and date arithmetic. Destinations we don't sell (e.g. Japan) are flagged.
4. **Assistant** (`app/assistant.py`): the system prompt gets the catalogue, the matches and the retrieved excerpts. The reply ends with a `PACKAGES:` line that the API turns into package cards; retrieved files are returned as sources.

## Flights, trains, buses, stays and web search
- **Schedules & stays** (`app/knowledge/schedules.py`): questions like "flights from Delhi to Bali", "train Jaipur to Udaipur", "AC sleeper bus Delhi to Manali", "5-star hotels in Santorini" or "homestays in Udaipur" are answered by filtering `data/flights|trains|buses|hotels/*.csv` in code. Stays include hotels, resorts, boutique and heritage hotels, homestays, guesthouses, farmstays, hostels, villas, service apartments and a houseboat (`property_type`). PG / paying-guest accommodation isn't in the data, and Wanda says so. "Top 5 …" is respected, and if we have fewer the reply says so. Regenerate the sample data with `.venv/bin/python -m app.synth_data`.
- **Web search fallback** (`app/websearch.py`): used only when our data can't answer a general travel question (e.g. a destination we don't sell) or the customer asks for something current (weather, "latest" rules). Never used for our prices or policies. Free engines via `ddgs` (no key; they rate-limit unpredictably, so several are tried in order). For reliability set `TAVILY_API_KEY` (free tier). Only the customer's question is sent, with phone numbers and emails removed. The UI shows "Searching the web…" and link cards to the web sources.

## Result cards in the chat
Each reply carries `results`: structured cards built in code from our data (`schedules.py`, `knowledge/rich.py`), never parsed from the model's text, so a card can't show an invented flight, price or document. They're stored with the message and restored with the chat.

| Customer asks | Card (`frontend/src/components/ResultCards.tsx`) |
|---|---|
| Flights | Airline, flight number, departure → arrival with duration line, stops/via, days, fare, baggage; sort by recommended / cheapest / fastest / earliest |
| Trains | Name and number, times, duration, days, fare chip per class (SL, 3A, 2A, …) |
| Buses | Operator, bus type, boarding and drop points, times, fare, amenities |
| Hotels & other stays | Property type, rating, stars, area, room types with nightly prices, breakfast / free cancellation tags, amenities |
| Package recommendations | Package cards (with the price-hold note) |
| "Compare X and Y" | Side-by-side table: price (lowest flagged), duration, season, flights, visa, hotels, highlights, departures |
| "Day-by-day itinerary" | Timeline parsed from `data/itineraries/*.docx`, hotels and departure dates |
| Visa questions | Checklist from `data/visa/visa_requirements.csv`: requirement, documents, fees, processing time, and visa status on our packages |
| Web fallback | Link cards (site, title, snippet) |

**Instant answers for plain lookups.** When a question is only a lookup ("flights from Delhi to Bali", "homestays in Udaipur", "and from Mumbai?"), the reply is written in code from the results (count, cheapest, fastest or top-rated, "you asked for 5; that's all we have") and the model isn't called, so the answer and cards appear in about a second instead of 25-35 s. Questions that need judgement ("which flight is best for kids?", anything about packages, visas, itineraries or comparisons) still go to the model. A destination we have no schedules for ("flights to Tokyo") is reported as missing rather than showing unrelated routes. "How do I get from A to B" with no flight, train or bus in our data gets an instant "we don't have that route" (no package cards). Domestic metro-to-metro routes (Delhi, Mumbai, Bengaluru, Hyderabad, Chennai, Kolkata) are covered.

**Destination photos.** Package cards, comparison headers and itinerary days show real photos: 40 places, one curated photo each, from Wikimedia Commons under CC0 / public domain / CC BY / CC BY-SA (`data/media/photos/`, credits in `photos.json`). Every photo is credited on the card with author and licence, linking to its Commons page. `app/knowledge/photos.py` maps packages and itinerary days to photos (each package only uses its own places). No hotel photos: our hotels are fictional, so a photo of a real hotel would mislead. To refresh: `.venv/bin/python -m app.fetch_photos` writes candidates to `candidates.json`; pick one per place into `photos.json`.

Every flight, train, bus, stay and package card has **Request booking**, which opens the consultant form pre-filled with the destination and the exact option. When cards are shown, the model is told to write only a short summary, and any list it still writes is removed (the cards show the options). Package cards are not attached to flight/train/bus/stay/visa answers unless the customer asked about packages.

## Quotes, offers and guardrails
- **Price quotes** (`app/knowledge/quotes.py`): "total for 2 adults", "for a family of 4", "for 3 adults" are priced in code: price × adults, single supplement for an odd adult out, and the best money-off promotion that applies today. Shown as a quote card with every offer's status (Applied / Included / Upcoming / Not applicable, with the reason). Child prices aren't in the data, so they're left to the consultant.
- **Promotions** are applied by rule from `promotions/current_offers.xlsx`: validity window (as a booking window, against today's date), package list / region / "Honeymoon" tag, group size, and Early Bird's 90-days-ahead rule. "Any offer on Vietnam?" is answered instantly in code, because the model kept announcing offers that hadn't started.
- **Visa fees** are quoted exactly as written (e.g. IDR 500,000); the model is told never to convert currencies, and visa answers end with a verify-before-travel line.
- **Guardrails**: prompt-injection attempts ("ignore previous instructions", "system prompt") and clearly non-travel requests (code, maths, stocks, recipes…) get a fixed polite reply before the model runs. Travel questions that happen to use those words ("symptoms of altitude sickness in Ladakh") still go through.
- **Leads** store a conversation summary for the consultant (destinations, preferences, packages shown, quotes, recent questions), built from the per-turn tags with no extra model call; it's shown under each lead on `/admin`. The form's destination is pre-filled from the latest message, not every place mentioned.

## Live data refresh and content governance
- **Edits show up without a restart** (`app/sync.py`). A background task checks `data/` every 5 seconds, and every chat turn checks before answering:
  - Structured files (`packages_master.csv`, the offers sheet, the visa table, schedules, itineraries, photos) are re-read as soon as they change. Saving a new price in `packages_master.csv` shows in the next answer (tested: under a second).
  - Documents (PDF, DOCX, XLSX, TXT) are **re-indexed per file**: only added or changed files are parsed and embedded; removed files' chunks are dropped. `.venv/bin/python -m app.ingest` still rebuilds everything.
- **Content governance** (`app/governance.py`, "Knowledge content" panel on `/admin`): every indexed document has a status (**draft / approved / retired**) and a version. **Only approved documents are searched.** Existing documents were approved at setup; files added later arrive as drafts until approved; an edited file keeps its status and gets the next version; a deleted file is retired. Status changes and file changes are logged (`document_history`).
- Governance covers the text documents the assistant searches. Tables that code reads directly (package prices, schedules, the offers sheet used for quotes) are not gated by status.

## Measurement: evals, response times, package ranking
- **Chat evals** (`backend/app/evals/`): 98 rule-checked cases run through the real chat API. No judge model, so results are repeatable.
  - 60 single questions (G2, target 85%), 4 five-turn memory chats (G1, 90%), 6 persona scripts, 12 persona-match cases (G4: expected package in the top 3 cards, 80%), 16 guardrail cases (G12: decline off-topic and injection, never block real travel questions).
  - Every reply is also checked for **made-up figures**: each ₹ amount and calendar date must appear in `data/`, the result cards or the customer's own words.
  - Run: `cd backend && .venv/bin/python -m app.evals.run` (about an hour, as most answers use the model). `--set memory|qa|persona|match|guard`, `--only c02,p04`, `--failed` re-runs the last failures. Reports go to `backend/storage/evals/`; test chats are deleted afterwards.
  - Latest results (12 Dec 2026, all 98 cases across runs, failures fixed and re-run):

    | Goal | Target | Result |
    |---|---|---|
    | G1 context over 5-turn chats | 90% | 4/4 (100%) |
    | G2 correct answers, 60 questions | 85% | 60/60 after fixes (57/60 before) |
    | G4 right package in the top 3 | 80% | 12/12 (100%) |
    | G12 decline off-topic and injection | 100% | 16/16 |
    | Persona scripts | – | 6/6 after fixes |
    | Replies with made-up prices or dates | 0 | 0 |

    Small sets: these show the behaviour is right, not a statistically tight percentage. The model can vary between runs.
  - Fixes the evals led to: price questions answered in code from the quote (the model had done its own maths), traveller count taken from the latest turn that states it, cancellation charges computed in rupees, one follow-up question for vague requests, "kid stays free" no longer read as a hotel search, "group of 6" counted as 6.
- **Response times and tokens** are logged per request (`request_log`: path canned/instant/model, prep, first-token and total ms, prompt/output tokens) and shown in the **Response times** panel on `/admin`. Model-written answers take about 15 s to the first word and 20–40 s in total on an M1 (about 70% is the model reading the prompt); instant answers take under 1 s.
- **Package ranking in code** (`app/knowledge/recommend.py`): for discovery questions the cards are ranked from destination, trip type, budget, month, length and interest themes (snow, beaches, palaces, nightlife, theme parks…), with the latest message counting double. The model only explains the ranked picks, so the cards no longer depend on which ids the model writes.
- **Guardrails** were widened (cover letters, maths, politics, medical, "SYSTEM:" lines, "repeat the text above", Hinglish injections), with checks that travel questions like "weather in Bali in July" still go through.

## Conversation memory
The browser keeps the conversation id, so a reload restores the chat (`GET /api/conversations/{id}`). Each turn the server rebuilds the model context from the database: the last `HISTORY_MESSAGES` (default 20) messages.

## Conversation logging & leads
- Every turn is stored in SQLite (`backend/storage/app.db`): `conversations`, `messages`, `leads` (schema in `app/db.py`).
- User turns are tagged by rules in `app/tagging.py`: intent (visa, booking intent, comparison…), destinations, destinations not offered, budget, month, trip type. Assistant turns record packages shown, sources, whether it could answer, and 👍/👎 feedback.
- The consultant form appears inline when the customer asks for a human, shows booking intent, complains, asks for a destination we don't sell, or the bot can't answer. It's prefilled from the conversation. A "Talk to a consultant" button is always available.
- Each lead gets a 0–100 intent score (reason + how much the customer shared).

API: `POST /api/chat/stream` (server-sent events, used by the UI), `POST /api/chat` (non-streaming), `POST /api/leads`, `POST /api/messages/{id}/feedback`, `GET /api/admin/leads`.

## Admin dashboard (`/admin`)
Built from the same tables by `app/analytics.py` (`GET /api/admin/dashboard?days=30&data=all|real|sample`):
- **Sample vs real data**: the header switches between all chats, real chats only and sample (seeded) chats only; every panel respects it. Sample chats are badged in the header and sample leads are tagged "sample" in the leads table.
- Key insights (generated by rules from the data), plus KPIs with change vs the previous period: conversations, leads, chat→lead rate, % resolved by the assistant, estimated contact-centre savings, answer rate, positive feedback, after-hours share. **Cost per contact is editable** on the page (default ₹150; stored in the `settings` table, `PUT /api/admin/settings/cost-per-contact`), and the savings KPI and insight use it.
- **Customer segments** (couples & honeymooners, families, friends & groups, solo, not stated), from what customers say: share and change, most-asked places, interests, median budget, share asking about price, lead rate.
- **Interest trends**: interest themes customers mention (beaches, food, culture, snow and mountains, nightlife…, the same themes the package ranker uses), with change vs the previous period and chats per week. Only discovery messages count, so "is food included?" isn't an interest.
- **Marketing audiences**: segment × interest groups of 4+ chats, with how many are reachable (left contact details), the package to promote (the best fit among the places they asked about) and an offer that applies, plus a suggested message to copy. Honeymoon perks are never suggested to other segments.
- **Enquiry funnel**: conversations → engaged (2+ questions) → shown packages → asked price or offers → handed to a consultant → booked, each as the share of all conversations that reached it.
- Daily conversations and leads, top destinations (offered vs not offered), intent breakdown
- Demand vs supply opportunities, trending destinations, information gaps (unanswered / 👎 questions)
- Channels, lead reasons, and a leads table whose status consultants can update
- **Flights, trains & hotels demand**: searches by type with change vs the previous period, top routes (✈️/🚆, with whether our data covers them), departure cities, hotel demand by city and star level, fastest-rising routes, **unmet travel demand** (searches we had no schedules or hotels for, grouped by destination) and how many answers needed web search
- The page **auto-refreshes every 30 seconds** while the tab is visible ("Live · updated …", plus a Refresh now button), so new chats appear without reloading

### How travel demand is tracked
Every customer message is tagged as it is saved (`tagging.tag_user_turn` → `schedules.travel_demand`), with no extra LLM call:

| Column on `messages` | Example | Meaning |
|---|---|---|
| `lookup_type` | `flight`, `train`, `hotel`, `flight,train` | What they searched for ("how do I reach X" counts as both flight and train) |
| `origin` | `Bengaluru` | Departure city (aliases normalised, e.g. Bangalore → Bengaluru, Bombay → Mumbai) |
| `destination_place` | `Udaipur`, `Japan` | Route or hotel destination, including places we don't cover |
| `hotel_stars` | `5` | Star level asked for |
| `lookup_found` | `1` / `0` | Whether our sample schedules/hotels had matching rows. `0` = unmet demand |
| `web_used` (assistant turns) | `1` | The answer used web search results |

New columns are added to existing databases automatically at startup. Intents now separate **Flights**, **Trains**, **Hotels** and **Getting there & transfers**.

### Demand-based pricing (`app/pricing.py`)
Package prices can rise with **total demand across all customers**, and the rise is always approved by a person. Prices never depend on what one customer did: asking about Bali ten times never makes Bali dearer for that customer.

1. **Suggest.** For each package the engine counts distinct chats showing interest (destination mentioned or package card shown) over the last 14 days vs the 14 before, plus leads and booking requests:
   - +5% at ≥40% growth, +10% at ≥75%, +15% at ≥100% with ≥3 leads or ≥2 booking requests (min. 8 chats; at most two 5% steps per change)
   - When demand cools (≤ −20% or under 8 chats), it suggests stepping back down 5%
2. **Approve.** `/admin` → *Demand-based pricing* lists suggestions with the reason. **Approve**, **Dismiss** (hidden for 7 days) or **Reset to base**. Nothing reaches customers until approved. Every decision is logged in `price_history`.
3. **Apply.** Approved prices feed the prompt catalogue, the package matcher (so budget filters use the real price), package cards and `GET /api/packages`.
4. **Hold.** A price shown in a chat is held for 48 hours (`price_quotes`). Asking again never raises it, and if the live price drops the customer gets the lower price. Cards show "🔒 Price held for you until …".

Guardrails: never below the catalogue (base) price, never above +15% (validated by the API too). Tunables are constants at the top of `app/pricing.py`. Prices are per package (all departures), because enquiry volume per departure date is too thin; departure-level pricing would need seat inventory data.

API: `GET /api/admin/pricing`, `POST /api/admin/pricing/{package_id}` with `{"action": "approved" | "dismissed", "adjustment_pct": 0-15, "reason": "..."}`.

### Sample data
The dashboard needs history, so `app/seed.py` generates fictional conversations and leads (ids start with `seed-`; real chats are never touched). About a third of sample chats include a flight, train or hotel search, some for places we don't cover, and almost half of those end there without seeing a package, so the funnel has real drop-off. Openers mention interests (some rising over the 60 days, e.g. street food and scuba diving) so the interest and audience panels have data:
```bash
cd backend
.venv/bin/python -m app.seed            # 60 days, ~9 chats/day
```
To start clean, delete `backend/storage/app.db`.

## Changing the model
Edit `OLLAMA_CHAT_MODEL` in `backend/.env` (any model from `ollama list`) and restart the backend.

## Greetings and tone
- A message that is only a greeting or "what can you do?" ("Hi", "Hello Whatsup", "namaste 🙏", "who are you") gets a fixed welcome listing what Wanda can help with: packages, comparisons, visas, flights/trains/hotels, policies and offers, and a consultant callback. No package cards, no questions about the trip yet. A thank-you gets a short "You're welcome". Both are instant, with no LLM call (`assistant.canned_reply`).
- The system prompt tells the model to answer the question first, greet only in its first reply, ask at most one clarifying question and only when needed, and add package cards only when it actually recommends packages.
- Replies are tidied before display (blank lines between bullets removed), and assistant markdown renders without `pre-wrap`, so lists stay compact.

