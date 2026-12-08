"""Vercel entrypoint. Vercel's FastAPI runtime looks for an ``app`` object in
index.py, so re-export the application factory result from here."""

from src.main import app

__all__ = ["app"]
