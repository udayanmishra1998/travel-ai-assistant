from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import db
from .config import get_settings
from .routers import admin, chat, health

settings = get_settings()
db.init()
app = FastAPI(title="Travel AI Assistant API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router)
app.include_router(chat.router)
app.include_router(admin.router)
app.mount("/api/media", StaticFiles(directory=settings.data_dir / "media"), name="media")
