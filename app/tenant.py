"""Which company a request belongs to, so each company only ever sees its own data.

A *company* is a customer of ours (a refrigeration service firm such as NCG).
Everything the app writes belongs to one company: jobs, photos, per-site
settings, the yes/no answers it learns from, and the AI spend meter.

How a request gets its company (until real logins exist):

- Each company has its own access key. A device opens the link once as
  https://<host>/?key=<company key>; a cookie remembers it, like DEMO_KEY did.
- DEMO_KEY still works and means the shared "demo" company.
- No key, or no keys configured at all (a laptop): the "demo" company. With any
  key configured, such a device can look at the demo but not change it.

Keys live in the `companies` table in Postgres, only as SHA-256 hashes (add one
with `python -m scripts.company add ncg "NCG Kyl AB"`). Without Postgres,
COMPANY_KEYS="ncg=<key>,other=<key>" in the environment does the same.

The company is held in a context variable for the length of one request.
app/db.py hands it to Postgres, where row level security enforces it a second
time (db/migrations/002_companies.sql), so a missed filter in the code can't
leak another company's rows.

When real logins come, only `company_for_key()` changes: the company then comes from
the signed-in user instead of a key.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar

DEMO = "demo"
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{1,39}")

_current: ContextVar[str] = ContextVar("company_id", default=DEMO)
_user: ContextVar[str | None] = ContextVar("user_id", default=None)      # the signed-in person (app/auth.py)


def current_user() -> str | None:
    return _user.get()


def set_user_for_request(user_id: str | None):
    return _user.set(user_id)


def reset_user(token) -> None:
    _user.reset(token)


def current() -> str:
    return _current.get()


def is_demo() -> bool:
    return current() == DEMO


@contextmanager
def use(company_id: str):
    """Run a block as one company (scripts, tests, startup)."""
    if not valid_id(company_id):
        raise ValueError(f"Bad company id: {company_id!r}")
    token = _current.set(company_id)
    try:
        yield company_id
    finally:
        _current.reset(token)


def set_for_request(company_id: str):
    return _current.set(company_id)


def reset(token) -> None:
    _current.reset(token)


def valid_id(company_id: str) -> bool:
    return bool(_ID.fullmatch(company_id or ""))


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _env_keys() -> dict[str, str]:
    """COMPANY_KEYS="ncg=abc,other=def" -> {hash: company id}."""
    out = {}
    for part in os.getenv("COMPANY_KEYS", "").split(","):
        cid, _, key = part.strip().partition("=")
        if valid_id(cid.strip()) and key.strip():
            out[hash_key(key.strip())] = cid.strip()
    return out


def any_keys(demo_key: str) -> bool:
    """Is anything protected by a key? If not, the app is open (a laptop)."""
    from . import db
    return bool(demo_key or _env_keys() or (db.ENABLED and db.has_companies()))


def company_for_key(key: str, demo_key: str) -> str | None:
    """The company this key opens, or None for an unknown key."""
    if not key:
        return None
    if demo_key and hmac.compare_digest(key.encode(), demo_key.encode()):
        return DEMO
    h = hash_key(key)
    env = _env_keys()
    for known, cid in env.items():
        if hmac.compare_digest(h, known):
            return cid
    from . import db
    if not db.ENABLED:
        return None
    hit = _cache.get(h)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    cid = db.company_for_key_hash(h)
    _cache[h] = (time.monotonic(), cid)
    return cid


_cache: dict[str, tuple[float, str | None]] = {}     # key hash -> (when, company); a removed key stops within a minute


def forget_keys() -> None:
    _cache.clear()
