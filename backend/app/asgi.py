"""ASGI entrypoint for servers importing an application object directly."""

from app.main import create_app

app = create_app()
