"""Vercel ASGI entrypoint for the MOKI FastAPI backend."""

from app.main import create_app

app = create_app()
