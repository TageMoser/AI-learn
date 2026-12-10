"""Entrypoint for hosts that look for `main:app` at the repo root (Vercel).

Locally you can still run `uvicorn app.main:app`; this file only re-exports it.
"""
from app.main import app  # noqa: F401
