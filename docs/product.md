# Product Notes — AI Travel Advisor & Customer Insights

## Goal of the case study
Show two things working end to end:
1. A customer-facing AI travel advisor that answers from the company's own content (RAG) and recommends packages.
2. An admin insights dashboard built from what customers actually ask in chat.

## App structure (React)
| Route | Purpose |
|---|---|
| `/` | Redirects to `/chats` |
| `/chats` | Travel assistant chatbot (customer view) |
| `/admin` | Customer insights dashboard (business view) |

---

## Proposed features

Priority: **P0** = must show in the demo, **P1** = nice to have, **P2** = mention as roadmap.

### A. `/chats`: Travel Assistant

| # | Feature | What it does | Priority |
|---|---|---|---|
| A1 | Conversational chat | Multi-turn chat with streaming replies; remembers context ("make it cheaper", "what about in May?") | P0 |
| A2 | Grounded Q&A (RAG) | Answers from package catalogue, FAQs, visa notes and destination guides, with source citations | P0 |
| A3 | Package recommendations | Asks about budget, dates, group type and interests, then shows matching packages as cards (image, price, duration, highlights) | P0 |
| A4 | Package comparison | "Compare Bali vs Thailand": side-by-side table of price, duration, inclusions and best season | P0 |
| A5 | Visa & travel requirements | Visa type, documents and processing time by nationality and destination | P1 |
| A6 | Itinerary view | Day-by-day itinerary for a chosen package, inside the chat | P1 |
| A7 | Lead capture & handover | When a user is interested or stuck, collect name, phone and preferred time, create a lead, and offer to "talk to a consultant" | P0 |
| A8 | Suggested prompts / quick replies | Starter chips ("Honeymoon under ₹1.5L", "Visa for Dubai") and follow-up suggestions | P1 |
| A9 | Fallback & guardrails | Says "I don't know" rather than inventing prices; stays on travel topics | P0 |
| A10 | Feedback | 👍/👎 on answers, which feeds the admin "information gaps" view | P1 |
| A11 | Multimedia | Show brochure PDFs and destination videos inline | P2 |
| A12 | Omnichannel | WhatsApp, mobile app and social channels | P2 (roadmap) |

### B. `/admin`: Customer Insights

| # | Feature | What it shows | Priority |
|---|---|---|---|
| B1 | KPI overview | Conversations, unique users, leads captured, enquiry-to-lead rate, estimated call/email deflection and savings | P0 |
| B2 | Top destinations & packages | Most searched destinations and packages over time | P0 |
| B3 | Trending interests | Rising themes (e.g. "workation", "visa-free", "monsoon trips") compared with the previous period | P1 |
| B4 | Intent breakdown | Share of info-seeking, price check, booking intent, visa, complaint | P0 |
| B5 | Information gaps | Unanswered or thumbs-down questions, grouped by topic, to show what content is missing | P0 |
| B6 | Demand vs supply | Destinations with high demand but few or no packages (new-product opportunities) | P0 |
| B7 | Traveller personas | Segments such as honeymooners, families, budget backpackers and luxury travellers, with size and preferences | P1 |
| B8 | Conversion funnel | Chat → recommendation shown → package viewed → lead → (booking) | P1 |
| B9 | Leads table | Captured leads with intent score, destination and status; hand off to consultants | P0 |
| B10 | Conversation explorer | Search and read individual chats with their tagged intents | P1 |
| B11 | AI-generated insight summary | LLM-written weekly brief: "Demand for Japan is up 40%; consider a cherry-blossom package" | P1 |
| B12 | Campaign suggestions | Target segments and messaging recommendations | P2 |
| B13 | Knowledge management | Upload PDFs and brochures, re-index, approval and versioning | P2 |
| A13 | Rich result cards (built) | Flight, train, bus and stay cards; comparison table; itinerary timeline; visa checklist; web link cards; Request booking on each | P1 |
| B15 | Demand-based pricing (built) | Price suggestions from aggregate package demand, admin approval, audit log, ≤ +15% cap, never below base, 48h price hold per chat | P1 |
| B14 | Travel demand (built) | Flight/train/hotel searches: top routes, departure cities, hotel cities and star mix, unmet demand, web-search fallback count; live auto-refresh | P1 |

---

## MVP scope (first demo) — ✅ confirmed 2026-12-11
- **Chat:** A1 conversational chat, A2 grounded Q&A, A3 recommendations, A4 comparison, A7 lead capture & handover, A9 guardrails
- **Admin:** B1 KPI overview, B2 top destinations, B4 intent breakdown, B5 information gaps, B6 demand vs supply, B9 leads table
- **Data:** sample pack in `data/` (12 packages, itineraries, FAQs, visa, policies, offers, guides, images; see `data/README.md`). Seeded sample conversations and leads, including requests for destinations not in the catalogue (e.g. Japan, Maldives), will drive the dashboard.

## Open questions
- Which LLM provider? (e.g. Claude)
- Backend language: Node or Python (FastAPI)?
- Vector store: local (Chroma/pgvector) or hosted?
- Currency and region focus (₹ / India outbound?)
- Do we need authentication on `/admin` for the demo?
