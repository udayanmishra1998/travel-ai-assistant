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

Frontend:
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Health check: http://localhost:8000/api/health

## Changing the model
Edit `OLLAMA_CHAT_MODEL` in `backend/.env` (any model from `ollama list`) and restart the backend.
