"""ASGI entry point: ``uvicorn connect4_api.main:app``."""
from connect4_api.api.app import create_app

app = create_app()
