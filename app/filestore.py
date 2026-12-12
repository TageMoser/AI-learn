"""Photo files in Supabase Storage (private bucket, same EU project as the database).

Used when SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SECRET_KEY)
are set. Plain HTTPS to Supabase's Storage API, so no extra package. The
bucket must be private: photos are only ever served through the app, which
checks the demo key first.

Voice recordings are never stored: they are sent to speech-to-text and dropped.
"""
from __future__ import annotations

import os
import urllib.error
import urllib.parse
import urllib.request

URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
KEY = os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
BUCKET = os.getenv("SUPABASE_BUCKET", "job-photos")
ENABLED = bool(URL and KEY)


def _headers(extra: dict | None = None) -> dict:
    h = {"apikey": KEY}
    if KEY.startswith("eyJ"):                    # legacy service_role key is a JWT; new sb_secret_ keys go in apikey only
        h["Authorization"] = f"Bearer {KEY}"
    return {**h, **(extra or {})}


def _url(path: str) -> str:
    return f"{URL}/storage/v1/object/{BUCKET}/{urllib.parse.quote(path)}"


def put(path: str, data: bytes, content_type: str) -> None:
    req = urllib.request.Request(_url(path), data=data, method="POST",
                                 headers=_headers({"Content-Type": content_type, "x-upsert": "true"}))
    with urllib.request.urlopen(req, timeout=20):
        pass


def get(path: str) -> bytes | None:
    req = urllib.request.Request(_url(path), headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):                 # Storage answers 400 "not found" for a missing object
            return None
        raise


def delete(paths: list[str]) -> None:
    if not paths:
        return
    import json
    req = urllib.request.Request(f"{URL}/storage/v1/object/{BUCKET}", method="DELETE",
                                 data=json.dumps({"prefixes": paths}).encode(),
                                 headers=_headers({"Content-Type": "application/json"}))
    with urllib.request.urlopen(req, timeout=20):
        pass
