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
1. **Knowledge index** (`app/knowledge/loaders.py`, `index.py`): PDFs, DOCX, XLSX, CSV and TXT under `data/` are split into chunks and stored in `backend/storage/vectors/`. Search is BM25 keyword, blended with Ollama embeddings when `nomic-embed-text` is installed.
2. **Package catalogue** (`catalogue.py`): `packages_master.csv` is the source of truth for prices, dates and inclusions.
3. **Matcher** (`matcher.py`): budget, month, trip type, duration and destination are pulled from the customer's words and the catalogue is filtered in code, because small local models are unreliable at price and date arithmetic. Destinations we don't sell (e.g. Japan) are flagged.
4. **Assistant** (`app/assistant.py`): the system prompt gets the catalogue, the matches and the retrieved excerpts. The reply ends with a `PACKAGES:` line that the API turns into package cards; retrieved files are returned as sources.

## Changing the model
Edit `OLLAMA_CHAT_MODEL` in `backend/.env` (any model from `ollama list`) and restart the backend.
