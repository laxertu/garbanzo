"""ASGI entry point: ``uvicorn garbanzo.main:app``."""
from garbanzo.api.app import create_app

app = create_app()
